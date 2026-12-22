"""Phase 8 - FileWorld: Sandbox thư mục làm việc cho nhóm tool 'files' (Tier 1) và 'bash' (Tier 2).

Khi persistent=True (--world=on): thao tác trong thư mục thật (mặc định ./workspace).
Khi persistent=False (--world=off): dùng thư mục tạm cô lập và tự xoá khi đóng.
"""
import re
import subprocess
import tempfile
import time
from pathlib import Path

from .. import agent_trace

_IGNORED_DIRS = {".git", "__pycache__", ".venv", "node_modules"}
_MAX_BASH_OUTPUT = 4000
_MAX_BASH_TIMEOUT = 30
_MAX_LIST_ENTRIES = 100
_MAX_SEARCH_HITS = 50

# Lớp chống tai nạn cơ bản cho demo local (không thay thế container/OS sandbox)
_BLOCKED_BASH_PATTERNS = [
    (re.compile(r"\brm\s+-[a-zA-Z]*[rf][a-zA-Z]*\s+(/|~|\$HOME|\.\.)(?:\s|$|/)"), "destructive rm outside workspace"),
    (re.compile(r"\b(mkfs|fdisk|parted|shutdown|reboot|halt|poweroff)\b"), "system administration command"),
    (re.compile(r"\bdd\s+if="), "raw disk write (dd)"),
    (re.compile(r":\(\)\s*\{"), "fork bomb"),
    (re.compile(r"\bsudo\b"), "privilege escalation (sudo)"),
]

_SEED_FILES = {
    "settings.json": (
        '{\n'
        '  "app_name": "demo-service",\n'
        '  "debug": true,\n'
        '  "max_retries": 3\n'
        '}\n'
    ),
    "app.py": (
        'import json\n'
        'from pathlib import Path\n'
        '\n'
        '# TODO: add structured logging\n'
        'def main():\n'
        '    cfg = json.loads(Path("settings.json").read_text(encoding="utf-8"))\n'
        '    mode = "DEBUG" if cfg["debug"] else "PROD"\n'
        '    print(f"{cfg[\'app_name\']} running in {mode} mode (retries={cfg[\'max_retries\']})")\n'
        '\n'
        '\n'
        'if __name__ == "__main__":\n'
        '    main()\n'
    ),
    "notes.md": (
        '# Project Notes\n'
        '\n'
        '- TODO: switch debug to false before release.\n'
        '- Keep all scripts runnable with `python3 app.py`.\n'
    ),
}


def _truncate(text: str, limit: int = _MAX_BASH_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated +{len(text) - limit} chars]"


class FileWorld:
    def __init__(self, root: str = "workspace", persistent: bool = True):
        self.persistent = persistent
        self._tmp: tempfile.TemporaryDirectory | None = None
        if persistent:
            self.root = Path(root).resolve()
            self.root.mkdir(parents=True, exist_ok=True)
            self.label = f"World.Files({root})"
        else:
            self._tmp = tempfile.TemporaryDirectory(prefix="agent_ws_")
            self.root = Path(self._tmp.name).resolve()
            self.label = "World.Files(temp)"

    def close(self) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def seed_if_empty(self) -> int:
        """Tạo vài tệp mẫu nếu thư mục workspace đang trống."""
        if any(self.root.iterdir()):
            return 0
        for rel, content in _SEED_FILES.items():
            target = self.root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return len(_SEED_FILES)

    def _trace(self, op: str, inp, out: str, t0: float, callee: str | None = None) -> str:
        agent_trace.log(f"Tool.{op}", callee or self.label, inp, out, (time.perf_counter() - t0) * 1000)
        return out

    def _resolve(self, rel_path: str) -> Path:
        raw = (rel_path or ".").strip()
        p = Path(raw)
        if p.is_absolute():
            raise ValueError(f"path '{rel_path}' must be relative to workspace (absolute paths are not allowed)")
        target = (self.root / p).resolve()
        if target != self.root and self.root not in target.parents:
            raise ValueError(f"path '{rel_path}' escapes workspace sandbox")
        return target

    def list_files(self, path: str = ".") -> str:
        t0 = time.perf_counter()
        try:
            base = self._resolve(path)
        except ValueError as e:
            return self._trace("list_files", {"path": path}, f"ERROR: {e}", t0)
        if not base.exists():
            return self._trace("list_files", {"path": path}, f"ERROR: path '{path}' not found", t0)
        if base.is_file():
            rel = base.relative_to(self.root).as_posix()
            return self._trace("list_files", {"path": path}, rel, t0)

        entries: list[str] = []
        truncated = False
        for item in sorted(base.rglob("*")):
            if any(part in _IGNORED_DIRS for part in item.relative_to(self.root).parts):
                continue
            rel = item.relative_to(self.root).as_posix()
            entries.append(rel + ("/" if item.is_dir() else ""))
            if len(entries) >= _MAX_LIST_ENTRIES:
                truncated = True
                break
        if not entries:
            out = f"(empty directory: {path})"
        else:
            out = "\n".join(entries)
            if truncated:
                out += f"\n... (truncated at {_MAX_LIST_ENTRIES} entries; pass a narrower subdirectory path)"
        return self._trace("list_files", {"path": path}, out, t0)

    def read_file(self, path: str, start_line: int = 1, end_line: int = 100) -> str:
        t0 = time.perf_counter()
        try:
            target = self._resolve(path)
        except ValueError as e:
            return self._trace("read_file", {"path": path}, f"ERROR: {e}", t0)
        if not target.exists():
            return self._trace("read_file", {"path": path}, f"ERROR: file '{path}' not found (try list_files)", t0)
        if target.is_dir():
            return self._trace("read_file", {"path": path}, f"ERROR: '{path}' is a directory (use list_files)", t0)
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            return self._trace("read_file", {"path": path}, f"ERROR: '{path}' is not a UTF-8 text file", t0)

        total = len(lines)
        start = max(1, int(start_line))
        end = min(total, max(start, int(end_line)))
        if total == 0:
            out = f"{path} (0 lines, empty file)"
        elif start > total:
            out = f"ERROR: start_line={start} exceeds total lines ({total}) in '{path}'"
        else:
            numbered = [f"{i}: {lines[i - 1]}" for i in range(start, end + 1)]
            header = f"# {path} (lines {start}-{end} of {total})"
            footer = f"\n... ({total - end} more lines; call read_file with start_line={end + 1})" if end < total else ""
            out = header + "\n" + "\n".join(numbered) + footer
        return self._trace("read_file", {"path": path, "start_line": start, "end_line": end}, out, t0)

    def search_files(self, pattern: str, path: str = ".") -> str:
        t0 = time.perf_counter()
        if not pattern:
            return self._trace("search_files", {"pattern": pattern}, "ERROR: pattern cannot be empty", t0)
        try:
            base = self._resolve(path)
            rx = re.compile(pattern)
        except (ValueError, re.error) as e:
            return self._trace("search_files", {"pattern": pattern, "path": path}, f"ERROR: {e}", t0)
        if not base.exists():
            return self._trace("search_files", {"pattern": pattern, "path": path}, f"ERROR: path '{path}' not found", t0)

        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        hits: list[str] = []
        truncated = False
        for fp in files:
            rel_parts = fp.relative_to(self.root).parts
            if any(part in _IGNORED_DIRS for part in rel_parts):
                continue
            try:
                text = fp.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            rel = fp.relative_to(self.root).as_posix()
            for idx, line in enumerate(text.splitlines(), start=1):
                if rx.search(line):
                    hits.append(f"{rel}:{idx}: {line}")
                    if len(hits) >= _MAX_SEARCH_HITS:
                        truncated = True
                        break
            if truncated:
                break

        if not hits:
            out = f"(no matches for /{pattern}/ in '{path}')"
        else:
            out = "\n".join(hits)
            if truncated:
                out += f"\n... (truncated at {_MAX_SEARCH_HITS} matches; narrow pattern or path)"
        return self._trace("search_files", {"pattern": pattern, "path": path}, out, t0)

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        t0 = time.perf_counter()
        try:
            target = self._resolve(path)
        except ValueError as e:
            return self._trace("edit_file", {"path": path}, f"ERROR: {e}", t0)
        if not target.exists() or target.is_dir():
            return self._trace("edit_file", {"path": path}, f"ERROR: file '{path}' not found (use write_file to create)", t0)
        if not old_text:
            return self._trace("edit_file", {"path": path}, "ERROR: old_text cannot be empty", t0)

        content = target.read_text(encoding="utf-8")
        count = content.count(old_text)
        if count == 0:
            return self._trace(
                "edit_file",
                {"path": path},
                f"ERROR: old_text not found in '{path}'. Call read_file('{path}') first to inspect exact content.",
                t0,
            )
        if count > 1:
            return self._trace(
                "edit_file",
                {"path": path},
                f"ERROR: old_text matched {count} places in '{path}'. Include more surrounding lines to make it unique.",
                t0,
            )
        updated = content.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        out = f"Edited '{path}': replaced 1 occurrence ({len(old_text)} -> {len(new_text)} chars)."
        return self._trace("edit_file", {"path": path}, out, t0)

    def write_file(self, path: str, content: str, overwrite: bool = False) -> str:
        t0 = time.perf_counter()
        try:
            target = self._resolve(path)
        except ValueError as e:
            return self._trace("write_file", {"path": path}, f"ERROR: {e}", t0)
        if target.exists() and target.is_dir():
            return self._trace("write_file", {"path": path}, f"ERROR: '{path}' is a directory", t0)
        if target.exists() and not overwrite:
            return self._trace(
                "write_file",
                {"path": path},
                f"ERROR: '{path}' already exists. Use edit_file for targeted changes, or pass overwrite=True.",
                t0,
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        out = f"Wrote '{path}' ({len(content)} chars)."
        return self._trace("write_file", {"path": path, "overwrite": overwrite}, out, t0)

    def run_bash(self, command: str, timeout: int = 15) -> str:
        t0 = time.perf_counter()
        cmd = (command or "").strip()
        if not cmd:
            return self._trace("run_bash", {"command": cmd}, "ERROR: command cannot be empty", t0, callee="World.Bash")
        for rx, reason in _BLOCKED_BASH_PATTERNS:
            if rx.search(cmd):
                return self._trace(
                    "run_bash",
                    {"command": cmd},
                    f"ERROR: command blocked by safety policy ({reason})",
                    t0,
                    callee="World.Bash",
                )
        sec = min(max(int(timeout), 1), _MAX_BASH_TIMEOUT)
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
                "run_bash",
                {"command": cmd, "timeout": sec},
                f"ERROR: command timeout after {sec}s",
                t0,
                callee="World.Bash",
            )
        except OSError as e:
            return self._trace("run_bash", {"command": cmd}, f"ERROR: {e}", t0, callee="World.Bash")

        stdout = _truncate(proc.stdout.strip()) if proc.stdout.strip() else "(empty)"
        stderr = _truncate(proc.stderr.strip()) if proc.stderr.strip() else "(empty)"
        out = f"exit_code: {proc.returncode}\nstdout:\n{stdout}\nstderr:\n{stderr}"
        return self._trace("run_bash", {"command": cmd, "timeout": sec}, out, t0, callee="World.Bash")


def register_file_tools(registry, file_world: FileWorld, contrastive: bool = True) -> None:
    """Đăng ký 5 tool thao tác tệp (Tier 1) với mô tả tương phản hoặc trung tính."""

    def list_files(path: str = ".") -> str:
        return file_world.list_files(path)

    def read_file(path: str, start_line: int = 1, end_line: int = 100) -> str:
        return file_world.read_file(path, start_line, end_line)

    def search_files(pattern: str, path: str = ".") -> str:
        return file_world.search_files(pattern, path)

    def edit_file(path: str, old_text: str, new_text: str) -> str:
        return file_world.edit_file(path, old_text, new_text)

    def write_file(path: str, content: str, overwrite: bool = False) -> str:
        return file_world.write_file(path, content, overwrite)

    if contrastive:
        list_files.__doc__ = """List files and folders inside the workspace sandbox.

        ALWAYS use list_files INSTEAD OF run_bash (ls, find, tree) to explore workspace files.

        Args:
            path: relative directory path inside workspace (default '.')
        """
        read_file.__doc__ = """Read a text file inside the workspace with line numbers.

        ALWAYS use read_file INSTEAD OF run_bash (cat, head, tail, nl, less) when inspecting file contents.
        DO NOT use read_file to manually count lines, tally frequencies, sort, or aggregate statistics over logs/CSVs —
        use run_bash (wc, grep -c, sort | uniq -c, awk, python3) for exact counts and aggregations.

        Args:
            path: relative file path inside workspace
            start_line: first line number to read, 1-indexed (default 1)
            end_line: last line number to read, inclusive (default 100)
        """
        search_files.__doc__ = """Search for a text or regex pattern across files in the workspace.

        ALWAYS use search_files INSTEAD OF run_bash (grep, rg, awk) to locate matching lines in workspace files.
        DO NOT use search_files to count occurrences, rank frequencies, or aggregate statistics — use run_bash instead.

        Args:
            pattern: text or regular expression to search for
            path: relative file or directory inside workspace (default '.')
        """
        edit_file.__doc__ = """Edit an existing file using exact search-and-replace.

        ALWAYS use edit_file INSTEAD OF run_bash (sed, awk, perl, echo >, python -c) for targeted edits.
        Read the file with read_file first so old_text matches exactly once.

        Args:
            path: relative file path inside workspace
            old_text: exact existing text to replace (must match uniquely)
            new_text: replacement text
        """
        write_file.__doc__ = """Create a new file or overwrite an entire file inside the workspace.

        ALWAYS use write_file INSTEAD OF run_bash (echo >, cat <<EOF >) when creating or replacing a whole file.
        For small edits to an existing file, prefer edit_file.

        Args:
            path: relative file path inside workspace
            content: full text content to write
            overwrite: set true only when intentionally replacing an existing file
        """
    else:
        list_files.__doc__ = """List files and folders inside the workspace.

        Args:
            path: relative directory path inside workspace (default '.')
        """
        read_file.__doc__ = """Read a text file inside the workspace.

        Args:
            path: relative file path inside workspace
            start_line: first line number to read (default 1)
            end_line: last line number to read (default 100)
        """
        search_files.__doc__ = """Search for a text or regex pattern across workspace files.

        Args:
            pattern: text or regular expression to search for
            path: relative file or directory inside workspace (default '.')
        """
        edit_file.__doc__ = """Replace exact text in an existing workspace file.

        Args:
            path: relative file path inside workspace
            old_text: exact existing text to replace
            new_text: replacement text
        """
        write_file.__doc__ = """Write text content to a file inside the workspace.

        Args:
            path: relative file path inside workspace
            content: full text content to write
            overwrite: set true to overwrite an existing file
        """

    for fn in (list_files, read_file, search_files, edit_file, write_file):
        registry.register(fn, tier=1, category="files")


def register_bash_tool(registry, file_world: FileWorld, contrastive: bool = True) -> None:
    """Đăng ký tool run_bash (Tier 2 — fallback) chạy trong thư mục sandbox của FileWorld."""

    def run_bash(command: str, timeout: int = 15) -> str:
        return file_world.run_bash(command, timeout)

    if contrastive:
        run_bash.__doc__ = """TIER 2 CLI TOOL — Run a bash/CLI command inside the workspace sandbox directory.

        PREFER run_bash for:
        1) Running scripts or tests (python3, unittest, pytest).
        2) Checking environment or system info (python3 --version, df, du).
        3) Exact counting, sorting, frequency analysis, or data aggregation over logs, CSVs, or multiple files
           (wc -l, grep -c, awk, sort | uniq -c, python3) instead of reading files manually and counting in your head.

        DO NOT use run_bash for simply reading files (use read_file, NOT cat/head/tail), locating matching lines
        (use search_files, NOT grep/rg), editing or writing files (use edit_file/write_file, NOT sed/awk/echo),
        listing files (use list_files, NOT ls/find), basic arithmetic (use calculator), current time (use get_current_time),
        or TODO database operations (use todo tools, NOT sqlite3).

        Args:
            command: bash command to execute inside the workspace directory
            timeout: max execution time in seconds, 1-30 (default 15)
        """
    else:
        run_bash.__doc__ = """Run a bash/CLI command inside the workspace directory.

        Args:
            command: bash command to execute
            timeout: max execution time in seconds (default 15)
        """

    registry.register(run_bash, tier=2, category="bash")
