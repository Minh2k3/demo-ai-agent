"""Phase 8 - BashRunner: Subprocess shell execution & safety policy inside a workspace root."""
import re
import subprocess
import time
from pathlib import Path

from ..observability import trace

MAX_BASH_OUTPUT = 4000
MAX_BASH_TIMEOUT = 30

# Lớp chống tai nạn cơ bản cho demo local (không thay thế container/OS sandbox)
BLOCKED_BASH_PATTERNS = [
    (re.compile(r"\brm\s+-[a-zA-Z]*[rf][a-zA-Z]*\s+(/|~|\$HOME|\.\.)(?:\s|$|/)"), "destructive rm outside workspace"),
    (re.compile(r"\b(mkfs|fdisk|parted|shutdown|reboot|halt|poweroff)\b"), "system administration command"),
    (re.compile(r"\bdd\s+if="), "raw disk write (dd)"),
    (re.compile(r":\(\)\s*\{"), "fork bomb"),
    (re.compile(r"\bsudo\b"), "privilege escalation (sudo)"),
]


def _truncate(text: str, limit: int = MAX_BASH_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated +{len(text) - limit} chars]"


class BashRunner:
    """Thực thi lệnh bash trong thư mục sandbox với safety policy & timeout."""

    label = "World.Bash"

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def _trace(self, inp, out: str, t0: float) -> str:
        trace.log("Tool.run_bash", self.label, inp, out, (time.perf_counter() - t0) * 1000)
        return out

    def run_bash(self, command: str, timeout: int = 15) -> str:
        t0 = time.perf_counter()
        cmd = (command or "").strip()
        if not cmd:
            return self._trace({"command": cmd}, "ERROR: command cannot be empty", t0)
        for rx, reason in BLOCKED_BASH_PATTERNS:
            if rx.search(cmd):
                return self._trace(
                    {"command": cmd},
                    f"ERROR: command blocked by safety policy ({reason})",
                    t0,
                )
        sec = min(max(int(timeout), 1), MAX_BASH_TIMEOUT)
        try:
            proc = subprocess.run(
                ["/bin/bash", "-c", cmd],
                cwd=str(self.root),
                capture_output=True,
                text=True,
                timeout=sec,
            )
        except subprocess.TimeoutExpired:
            return self._trace(
                {"command": cmd, "timeout": sec},
                f"ERROR: command timeout after {sec}s",
                t0,
            )
        except OSError as e:
            return self._trace({"command": cmd}, f"ERROR: {e}", t0)

        stdout = _truncate(proc.stdout.strip()) if proc.stdout.strip() else "(empty)"
        stderr = _truncate(proc.stderr.strip()) if proc.stderr.strip() else "(empty)"
        out = f"exit_code: {proc.returncode}\nstdout:\n{stdout}\nstderr:\n{stderr}"
        return self._trace({"command": cmd, "timeout": sec}, out, t0)
