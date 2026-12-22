"""Phase 2 - ToolRegistry: JSON Schema introspection and safe tool dispatch."""
import inspect
import re
import time
from typing import Callable, Literal, get_args, get_origin

from ..core.types import ToolCall, ToolSpec
from ..observability import trace
from .policy import build_policy_prompt

_TYPES = {int: "integer", float: "number", str: "string", bool: "boolean"}


def _arg_docs(doc: str) -> dict:
    out, in_args = {}, False
    for line in doc.splitlines():
        s = line.strip()
        if s.lower().startswith("args:"):
            in_args = True
        elif in_args and ":" in s:
            k, v = s.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def _extract_description(doc: str) -> str:
    """Lấy toàn bộ phần mô tả trước mục 'Args:' (giữ nguyên các đoạn tương phản nhiều dòng)."""
    parts = re.split(r"\n[ \t]*Args:[ \t]*(?:\n|$)", doc, maxsplit=1, flags=re.IGNORECASE)
    return parts[0].strip()


def _param_schema(annotation, description: str) -> dict:
    schema: dict = {"description": description}
    if get_origin(annotation) is Literal:
        values = list(get_args(annotation))
        if values:
            schema["type"] = _TYPES.get(type(values[0]), "string")
            schema["enum"] = values
            return schema
    schema["type"] = _TYPES.get(annotation, "string")
    return schema


class ToolRegistry:
    def __init__(self):
        self._fns: dict[str, Callable] = {}
        self._specs: dict[str, ToolSpec] = {}

    def register(self, fn: Callable, *, tier: int = 1, category: str = "general") -> Callable:
        doc = inspect.getdoc(fn) or ""
        adocs = _arg_docs(doc)
        props, required = {}, []
        for pname, p in inspect.signature(fn).parameters.items():
            props[pname] = _param_schema(p.annotation, adocs.get(pname, pname))
            if p.default is inspect.Parameter.empty:
                required.append(pname)
        self._fns[fn.__name__] = fn
        self._specs[fn.__name__] = ToolSpec(
            fn.__name__,
            _extract_description(doc),
            {"type": "object", "properties": props, "required": required},
            tier=tier,
            category=category,
        )
        return fn

    def specs(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def names(self) -> list[str]:
        return list(self._fns)

    def policy_prompt(self, lang: str = "vi") -> str:
        return build_policy_prompt(self.specs(), lang=lang)

    def dispatch(self, call: ToolCall, caller: str = "Caller") -> str:
        """Chạy tool. Lỗi KHÔNG làm crash: trả chuỗi lỗi để LLM đọc được (dùng ở Phase 3)."""
        t0 = time.perf_counter()
        try:
            if call.name not in self._fns:
                raise KeyError(f"unknown tool '{call.name}', available: {self.names()}")
            out = str(self._fns[call.name](**call.arguments))
        except Exception as e:
            out = f"ERROR: {type(e).__name__}: {e}"
        trace.log(caller, f"Tool.{call.name}", call.arguments, out, (time.perf_counter() - t0) * 1000)
        return out
