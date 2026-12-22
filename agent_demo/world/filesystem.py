"""Phase 8 - FileWorld: Sandbox thư mục làm việc cho nhóm tool 'files' (Tier 1).

Khi persistent=True (--world=on): thao tác trong thư mục thật (mặc định ./workspace).
Khi persistent=False (--world=off): dùng thư mục tạm cô lập và tự xoá khi đóng.
"""
import re
import tempfile
import time
from pathlib import Path

from ..observability import trace
from .bash import BashRunner

_IGNORED_DIRS = {".git", "__pycache__", ".venv", "node_modules"}
_MAX_LIST_ENTRIES = 100
_MAX_SEARCH_HITS = 50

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
        self.bash = BashRunner(self.root)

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
        trace.log(f"Tool.{op}", callee or self.label, inp, out, (time.perf_counter() - t0) * 1000)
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
        """Delegate bash execution inside this workspace to BashRunner."""
        return self.bash.run_bash(command, timeout=timeout)
