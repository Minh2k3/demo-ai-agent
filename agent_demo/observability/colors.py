"""Màu ANSI cho REPL và trace log (không dùng thư viện ngoài).

Tự bật khi xuất ra terminal (TTY), tự tắt khi pipe ra file hoặc khi đặt NO_COLOR=1 / COLOR=0 / --color=off.
"""
import os
import sys

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
MAGENTA = "\033[95m"  # tím (memory)
CYAN = "\033[96m"
GRAY = "\033[90m"

_mode_override: str | None = None


def configure(mode: str | None = None) -> None:
    """Đặt chế độ màu ('auto' | 'on' | 'off' | None)."""
    global _mode_override
    _mode_override = mode


def enabled() -> bool:
    if os.getenv("NO_COLOR"):
        return False
    mode = (_mode_override if _mode_override is not None else os.getenv("COLOR", "")).strip().lower()
    if mode in {"0", "off", "false", "never"}:
        return False
    if mode in {"1", "on", "true", "always"}:
        return True
    if os.getenv("FORCE_COLOR", "").strip() not in {"", "0"}:
        return True
    return sys.stdout.isatty()


def paint(text: str, *styles: str) -> str:
    if not styles or not enabled():
        return text
    return "".join(styles) + text + RESET


def prompt_paint(text: str, *styles: str) -> str:
    """Tô màu prompt cho input(); bọc \\001/\\002 nếu readline đang hoạt động để không lệch con trỏ."""
    if not styles or not enabled():
        return text
    prefix = "".join(styles)
    if "readline" in sys.modules:
        return f"\001{prefix}\002{text}\001{RESET}\002"
    return f"{prefix}{text}{RESET}"


def trace_color(callee: str) -> str:
    """Chọn màu theo loại thành phần được gọi trong trace."""
    if callee == "[skipped]":
        return GRAY
    if callee.startswith("LLM["):
        return YELLOW
    if callee.startswith(("Memory.", "LongMemory.")):
        return MAGENTA
    if callee.startswith("Tool."):
        return BLUE
    if callee.startswith("World."):
        return CYAN
    if callee in {"Agent.run", "PeerRoom.run"}:
        return GREEN
    if callee in {"AgentA", "PeerRoom"}:
        return CYAN
    if callee == "AgentB":
        return MAGENTA
    return ""
