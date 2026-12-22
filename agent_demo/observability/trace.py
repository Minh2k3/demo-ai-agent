"""Phase 0 - Trace: in ra "ai gọi ai, input/output là gì".

Bật/tắt bằng biến môi trường TRACE=1 (mặc định bật) hoặc observability.trace.configure(bool).
"""
import functools
import json
import os
import time

from . import colors

_step = 0
_enabled_override: bool | None = None


def configure(is_enabled: bool | None = None) -> None:
    """Đặt trạng thái bật/tắt trace tường minh (None = quay lại đọc env TRACE)."""
    global _enabled_override
    _enabled_override = is_enabled


def enabled() -> bool:
    if _enabled_override is not None:
        return _enabled_override
    return os.getenv("TRACE", "1") != "0"


def reset_step() -> None:
    global _step
    _step = 0


def _fmt(obj, limit: int = 300) -> str:
    try:
        s = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    except Exception:
        s = repr(obj)
    return s if len(s) <= limit else s[:limit] + f"...(+{len(s) - limit} chars)"


def log(caller: str, callee: str, inp, out, ms: float | None = None) -> None:
    """In 1 block trace có tô màu theo thành phần."""
    global _step
    if not enabled():
        return
    _step += 1
    is_err = isinstance(out, str) and out.startswith("ERROR")
    is_skipped = callee == "[skipped]"
    color = colors.RED if is_err else colors.trace_color(callee)
    header_styles = (colors.GRAY,) if is_skipped else ((colors.BOLD, color) if color else (colors.BOLD,))
    header = colors.paint(f"[{_step}] {caller} ──▶ {callee}", *header_styles)
    timing = colors.paint(f"  ({ms:.0f}ms)", colors.DIM) if ms is not None else ""
    bar = colors.paint("│", color) if color else "│"
    in_label = colors.paint("in :", colors.DIM)
    out_label = colors.paint("out:", colors.RED if is_err else colors.DIM)
    in_val = colors.paint(_fmt(inp), colors.GRAY) if is_skipped else _fmt(inp)
    if is_err:
        out_val = colors.paint(_fmt(out), colors.RED)
    elif is_skipped:
        out_val = colors.paint(_fmt(out), colors.GRAY)
    else:
        out_val = _fmt(out)
    print(f"{header}{timing}")
    print(f"    {bar} {in_label} {in_val}")
    print(f"    {bar} {out_label} {out_val}")


def traced(caller: str, callee: str):
    """Decorator: log mỗi lần hàm được gọi. Input = args/kwargs (bỏ self)."""

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            t0 = time.perf_counter()
            shown = args[1:] if args and hasattr(args[0], "__dict__") else args
            try:
                out = fn(*args, **kwargs)
            except Exception as e:
                log(caller, callee, {"args": shown, "kwargs": kwargs}, f"ERROR {type(e).__name__}: {e}",
                    (time.perf_counter() - t0) * 1000)
                raise
            log(caller, callee, {"args": shown, "kwargs": kwargs}, out, (time.perf_counter() - t0) * 1000)
            return out

        return wrapper

    return deco
