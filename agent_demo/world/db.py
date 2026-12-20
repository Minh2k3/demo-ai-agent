"""Phase 4 - Thế giới bên ngoài: SQLite (bảng todos) + file export trong ./out/.

Khi persistent=False (--world=off): dùng SQLite in-memory và không ghi file ra ổ đĩa (FakeWorld).
"""
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path

from .. import agent_trace


class TodoWorld:
    def __init__(self, db_path: str = "todo.db", out_dir: str = "out", persistent: bool = True):
        self.persistent = persistent
        self.db_path = db_path if persistent else ":memory:"
        self.out_dir = Path(out_dir)
        self.fake_files: dict[str, str] = {}  # chỉ dùng khi persistent=False
        self.label = f"World.SQLite({db_path})" if persistent else "World.FakeMemory"
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open'
            )"""
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def seed_if_empty(self) -> int:
        """Tạo vài todo mẫu (có cả việc quá hạn) nếu bảng đang trống."""
        n = self.conn.execute("SELECT COUNT(*) FROM todos").fetchone()[0]
        if n > 0:
            return 0
        today = date.today()
        samples = [
            ("Gửi báo cáo sprint", (today - timedelta(days=3)).isoformat(), "open"),
            ("Review PR thanh toán", (today - timedelta(days=1)).isoformat(), "open"),
            ("Chuẩn bị slide demo", (today + timedelta(days=2)).isoformat(), "open"),
            ("Cập nhật tài liệu API", (today - timedelta(days=5)).isoformat(), "done"),
        ]
        self.conn.executemany("INSERT INTO todos (title, due, status) VALUES (?, ?, ?)", samples)
        self.conn.commit()
        return len(samples)

    def _trace(self, op: str, inp, out, t0: float):
        agent_trace.log(f"Tool.{op}", self.label, inp, out, (time.perf_counter() - t0) * 1000)
        return out

    def add_todo(self, title: str, due: str = "") -> str:
        t0 = time.perf_counter()
        cur = self.conn.execute("INSERT INTO todos (title, due, status) VALUES (?, ?, 'open')",
                                (title.strip(), due.strip()))
        self.conn.commit()
        return self._trace("add_todo", {"title": title, "due": due},
                           f"Created todo #{cur.lastrowid}: {title} (due: {due or 'none'})", t0)

    def list_todos(self, filter: str = "all", limit: int = 20) -> str:
        t0 = time.perf_counter()
        today = date.today().isoformat()
        f = (filter or "all").lower()
        if f == "open":
            rows = self.conn.execute("SELECT * FROM todos WHERE status='open' ORDER BY id LIMIT ?", (limit,)).fetchall()
        elif f == "done":
            rows = self.conn.execute("SELECT * FROM todos WHERE status='done' ORDER BY id LIMIT ?", (limit,)).fetchall()
        elif f == "overdue":
            rows = self.conn.execute(
                "SELECT * FROM todos WHERE status='open' AND due != '' AND due < ? ORDER BY id LIMIT ?",
                (today, limit)).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM todos ORDER BY id LIMIT ?", (limit,)).fetchall()

        if not rows:
            out = f"(Không có todo nào khớp filter='{f}')"
        else:
            lines = []
            for r in rows:
                tag = " [OVERDUE]" if r["status"] == "open" and r["due"] and r["due"] < today else ""
                lines.append(f"#{r['id']} [{r['status']}] {r['title']} (due: {r['due'] or 'none'}){tag}")
            out = "\n".join(lines)
        return self._trace("list_todos", {"filter": f}, out, t0)

    def update_todo(self, todo_id: int, title: str = "", due: str = "", status: str = "") -> str:
        t0 = time.perf_counter()
        tid = int(todo_id)
        row = self.conn.execute("SELECT * FROM todos WHERE id=?", (tid,)).fetchone()
        if not row:
            return self._trace("update_todo", {"todo_id": tid}, f"ERROR: todo id {tid} not found", t0)
        if status and status not in {"open", "done"}:
            return self._trace("update_todo", {"todo_id": tid, "status": status},
                               f"ERROR: invalid status '{status}' (chỉ nhận 'open' hoặc 'done')", t0)
        new_title = title.strip() or row["title"]
        new_due = due.strip() or row["due"]
        new_status = status.strip() or row["status"]
        self.conn.execute("UPDATE todos SET title=?, due=?, status=? WHERE id=?",
                          (new_title, new_due, new_status, tid))
        self.conn.commit()
        out = f"Updated todo #{tid}: [{new_status}] {new_title} (due: {new_due or 'none'})"
        return self._trace("update_todo", {"todo_id": tid, "title": new_title, "due": new_due, "status": new_status},
                           out, t0)

    def delete_todo(self, todo_id: int) -> str:
        t0 = time.perf_counter()
        tid = int(todo_id)
        cur = self.conn.execute("DELETE FROM todos WHERE id=?", (tid,))
        self.conn.commit()
        if cur.rowcount == 0:
            return self._trace("delete_todo", {"todo_id": tid}, f"ERROR: todo id {tid} not found", t0)
        return self._trace("delete_todo", {"todo_id": tid}, f"Deleted todo #{tid}", t0)

    def export_summary(self, filename: str, content: str) -> str:
        t0 = time.perf_counter()
        name = Path(filename).name
        if not name or name != filename.strip() or ".." in filename or "/" in filename or "\\" in filename:
            return self._trace("export_summary", {"filename": filename},
                               "ERROR: chỉ được ghi tên file đơn giản bên trong thư mục ./out/ (không chứa / hoặc ..)", t0)
        if not name.endswith(".md"):
            name += ".md"
        if not self.persistent:
            self.fake_files[name] = content
            return self._trace("export_summary", {"filename": name},
                               f"[in-memory only, --world=off] Saved {name} ({len(content)} chars)", t0)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        target = (self.out_dir / name).resolve()
        if self.out_dir.resolve() not in target.parents:
            return self._trace("export_summary", {"filename": filename}, "ERROR: path outside ./out/", t0)
        target.write_text(content, encoding="utf-8")
        return self._trace("export_summary", {"filename": str(target)},
                           f"Exported {target} ({len(content)} chars)", t0)


def register_todo_tools(registry, world: TodoWorld) -> None:
    """Đăng ký 5 tool thao tác với TodoWorld vào ToolRegistry."""

    def add_todo(title: str, due: str = "") -> str:
        """Thêm một công việc mới vào danh sách TODO.

        Args:
            title: tiêu đề công việc
            due: hạn chót dạng YYYY-MM-DD (có thể để trống)
        """
        return world.add_todo(title, due)

    def list_todos(filter: str = "all") -> str:
        """Liệt kê các công việc TODO hiện có.

        Args:
            filter: bộ lọc gồm 'all', 'open', 'done', hoặc 'overdue' (quá hạn)
        """
        return world.list_todos(filter)

    def update_todo(todo_id: int, title: str = "", due: str = "", status: str = "") -> str:
        """Cập nhật tiêu đề, hạn chót hoặc trạng thái của một công việc theo ID.

        Args:
            todo_id: mã số ID của công việc cần cập nhật
            title: tiêu đề mới (để trống nếu giữ nguyên)
            due: hạn chót mới dạng YYYY-MM-DD (để trống nếu giữ nguyên)
            status: trạng thái mới 'open' hoặc 'done' (để trống nếu giữ nguyên)
        """
        return world.update_todo(todo_id, title, due, status)

    def delete_todo(todo_id: int) -> str:
        """Xoá một công việc TODO theo ID.

        Args:
            todo_id: mã số ID của công việc cần xoá
        """
        return world.delete_todo(todo_id)

    def export_summary(filename: str, content: str) -> str:
        """Xuất nội dung tóm tắt ra file markdown (.md) trong thư mục ./out/.

        Args:
            filename: tên file đơn giản, ví dụ 'summary.md' (không chứa đường dẫn)
            content: nội dung markdown cần ghi
        """
        return world.export_summary(filename, content)

    for fn in (add_todo, list_todos, update_todo, delete_todo, export_summary):
        registry.register(fn)
