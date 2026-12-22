"""Phase 2 & 8 - Tools (ACI): LLM chỉ đề xuất {name, arguments}; CODE CỦA BẠN mới là thứ chạy tool."""
import ast
import inspect
import operator
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Literal, get_args, get_origin

from . import agent_trace

_TYPES = {int: "integer", float: "number", str: "string", bool: "boolean"}
VALID_TOOL_POLICIES = ("strict", "descriptions_only", "neutral")


def normalize_tool_policy(policy: str | None) -> str:
    val = (policy or "strict").strip().lower()
    if val not in VALID_TOOL_POLICIES:
        raise ValueError(f"tool_policy không hợp lệ: '{policy}'. Chọn một trong: {', '.join(VALID_TOOL_POLICIES)}")
    return val


@dataclass
class ToolSpec:
    """Mô tả tool gửi cho LLM (format chuẩn, adapter dịch sang từng provider)."""
    name: str
    description: str
    parameters: dict  # JSON schema
    tier: int = 1  # 1 = tool chuyên dụng (ưu tiên), 2 = công cụ tổng quát / fallback (vd run_bash)
    category: str = "general"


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
        """Sinh khối quy tắc phân cấp công cụ khi registry có cả Tier 1 (chuyên dụng) và Tier 2 (fallback)."""
        tier1 = [s.name for s in self._specs.values() if s.tier == 1]
        tier2 = [s.name for s in self._specs.values() if s.tier >= 2]
        if not tier1 or not tier2:
            return ""
        t1_list = ", ".join(tier1)
        t2_list = ", ".join(tier2)
        if lang == "vi":
            return (
                "\n\nQuy tắc phân cấp sử dụng công cụ (BẮT BUỘC tuân theo):\n"
                f"- Tầng 1 — Công cụ chuyên dụng (ƯU TIÊN cho thao tác tệp & nghiệp vụ): {t1_list}.\n"
                "  Luôn dùng Tầng 1 cho: đọc tệp (`read_file`, KHÔNG dùng `cat`/`head`/`tail`), tìm dòng khớp chữ "
                "(`search_files`, KHÔNG dùng `grep`/`rg`), sửa/ghi tệp (`edit_file`/`write_file`, KHÔNG dùng `sed`/`awk`/`echo`), "
                "liệt kê tệp (`list_files`, KHÔNG dùng `ls`/`find`), tính toán (`calculator`), xem giờ (`get_current_time`), "
                "thao tác TODO (KHÔNG dùng `sqlite3`).\n"
                f"- Tầng 2 — Công cụ CLI tổng quát ({t2_list}):\n"
                "  ƯU TIÊN dùng Tầng 2 cho: (1) chạy script/test (`python3`, `unittest`), (2) kiểm tra môi trường/hệ thống, "
                "và (3) đếm chính xác, sắp xếp, thống kê tần suất hoặc tổng hợp dữ liệu trên log/CSV/nhiều tệp "
                "(`wc`, `grep -c`, `sort | uniq -c`, `awk`) — KHÔNG dùng `read_file` để tự đếm nhẩm bằng mắt."
            )
        return (
            "\n\nTool Selection Hierarchy (STRICTLY follow):\n"
            f"- Tier 1 — Dedicated tools (PREFERRED for file I/O & domain tasks): {t1_list}.\n"
            "  ALWAYS use Tier 1 for: reading files (`read_file`, NOT `cat`/`head`/`tail`), locating matching lines "
            "(`search_files`, NOT `grep`/`rg`), editing/writing files (`edit_file`/`write_file`, NOT `sed`/`awk`/`echo`), "
            "listing files (`list_files`, NOT `ls`/`find`), arithmetic (`calculator`), current time (`get_current_time`), "
            "and TODO operations (NOT `sqlite3`).\n"
            f"- Tier 2 — General CLI tools ({t2_list}):\n"
            "  PREFER Tier 2 for: (1) running scripts or tests (`python3`, `unittest`), (2) checking environment/system info, "
            "and (3) exact counting, sorting, frequency analysis, or data aggregation across logs, CSVs, or multiple files "
            "(`wc`, `grep -c`, `sort | uniq -c`, `awk`) — DO NOT use `read_file` to manually count or tally in your head."
        )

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


def build_registry(
    names: list[str],
    world=None,
    long_memory=None,
    file_world=None,
    tool_policy: str = "strict",
) -> ToolRegistry | None:
    """names rỗng/'none' -> None (thành phần Tools TẮT, không gửi tools= cho LLM)."""
    names = [n for n in names if n and n != "none"]
    if not names:
        return None
    policy = normalize_tool_policy(tool_policy)
    contrastive = policy != "neutral"
    reg = ToolRegistry()
    for n in names:
        if n in BUILTIN:
            reg.register(BUILTIN[n], tier=1, category=n)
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
        elif n == "files":
            if file_world is None:
                raise ValueError("Tool group 'files' cần FileWorld")
            from .world.files import register_file_tools
            register_file_tools(reg, file_world, contrastive=contrastive)
        elif n == "bash":
            if file_world is None:
                raise ValueError("Tool group 'bash' cần FileWorld")
            from .world.files import register_bash_tool
            register_bash_tool(reg, file_world, contrastive=contrastive)
        else:
            raise ValueError(
                f"Unknown tool group '{n}'. Có: {list(BUILTIN) + ['todo', 'memory', 'files', 'bash']}"
            )
    return reg
