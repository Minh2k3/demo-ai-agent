"""Phase 2 - Tools: LLM chỉ đề xuất {name, arguments}; CODE CỦA BẠN mới là thứ chạy tool."""
import ast
import inspect
import operator
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from . import agent_trace

_TYPES = {int: "integer", float: "number", str: "string", bool: "boolean"}


@dataclass
class ToolSpec:
    """Mô tả tool gửi cho LLM (format chuẩn, adapter dịch sang từng provider)."""
    name: str
    description: str
    parameters: dict  # JSON schema


@dataclass
class ToolCall:
    """Ý định gọi tool mà LLM trả về (đã chuẩn hoá: arguments luôn là dict)."""
    id: str
    name: str
    arguments: dict
    meta: dict | None = None  # dữ liệu riêng provider cần gửi lại (vd Gemini thoughtSignature)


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


class ToolRegistry:
    def __init__(self):
        self._fns: dict[str, Callable] = {}
        self._specs: dict[str, ToolSpec] = {}

    def register(self, fn: Callable) -> Callable:
        doc = inspect.getdoc(fn) or ""
        adocs = _arg_docs(doc)
        props, required = {}, []
        for pname, p in inspect.signature(fn).parameters.items():
            props[pname] = {"type": _TYPES.get(p.annotation, "string"),
                            "description": adocs.get(pname, pname)}
            if p.default is inspect.Parameter.empty:
                required.append(pname)
        self._fns[fn.__name__] = fn
        self._specs[fn.__name__] = ToolSpec(
            fn.__name__, doc.split("\n\n")[0].split("Args:")[0].strip(),
            {"type": "object", "properties": props, "required": required})
        return fn

    def specs(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def names(self) -> list[str]:
        return list(self._fns)

    def dispatch(self, call: ToolCall, caller: str = "Caller") -> str:
        """Chạy tool. Lỗi KHÔNG làm crash: trả chuỗi lỗi để LLM đọc được (dùng ở Phase 3)."""
        t0 = time.perf_counter()
        try:
            if call.name not in self._fns:
                raise KeyError(f"unknown tool '{call.name}', available: {self.names()}")
            out = str(self._fns[call.name](**call.arguments))
        except Exception as e:
            out = f"ERROR: {type(e).__name__}: {e}"
        agent_trace.log(caller, f"Tool.{call.name}", call.arguments, out, (time.perf_counter() - t0) * 1000)
        return out


# ---------- Tools thuần (chưa đụng thế giới bên ngoài) ----------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.FloorDiv: operator.floordiv}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported expression")


def calculator(expression: str) -> str:
    """Evaluate a basic arithmetic expression, e.g. '(17*23)+5'.

    Args:
        expression: math expression containing only numbers and + - * / ** % //
    """
    return str(_eval(ast.parse(expression, mode="eval").body))


def get_current_time() -> str:
    """Get the current local date and time in ISO format."""
    return datetime.now().isoformat(timespec="seconds")


BUILTIN = {"calc": calculator, "time": get_current_time}


def build_registry(names: list[str], world=None, long_memory=None) -> ToolRegistry | None:
    """names rỗng/'none' -> None (thành phần Tools TẮT, không gửi tools= cho LLM)."""
    names = [n for n in names if n and n != "none"]
    if not names:
        return None
    reg = ToolRegistry()
    for n in names:
        if n in BUILTIN:
            reg.register(BUILTIN[n])
        elif n == "todo":
            if world is None:
                raise ValueError("Tool group 'todo' cần TodoWorld")
            from .world.db import register_todo_tools
            register_todo_tools(reg, world)
        elif n == "memory":
            if long_memory is None:
                raise ValueError("Tool group 'memory' cần LongMemory (--memory-long=on)")
            from .memory import register_memory_tools
            register_memory_tools(reg, long_memory)
        else:
            raise ValueError(f"Unknown tool group '{n}'. Có: {list(BUILTIN) + ['todo', 'memory']}")
    return reg
