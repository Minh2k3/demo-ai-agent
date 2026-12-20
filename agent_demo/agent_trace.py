"""Phase 0 - Trace: in ra "ai gọi ai, input/output là gì".

(Đặt tên agent_trace để không đụng module stdlib `trace`.)
Bật/tắt bằng biến môi trường TRACE=1 (mặc định bật).
"""
import functools
import json
import os
import time

_step = 0


def enabled() -> bool:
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
    """In 1 block trace."""
    global _step
    if not enabled():
        return
    _step += 1
    t = f"  ({ms:.0f}ms)" if ms is not None else ""
    print(f"[{_step}] {caller} ──▶ {callee}{t}")
    print(f"     in : {_fmt(inp)}")
    print(f"     out: {_fmt(out)}")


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
