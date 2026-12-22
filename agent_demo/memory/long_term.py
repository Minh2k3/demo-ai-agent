"""Phase 6 - Long-term memory: facts lưu NGOÀI tiến trình (bảng `memories` trong SQLite)."""
import sqlite3
import time
from datetime import datetime

from ..observability import trace
from ..world.sqlite import open_sqlite


class LongMemory:
    """Long-term memory = facts lưu NGOÀI tiến trình (bảng `memories` trong SQLite), nạp lại vào system prompt.

    Ghi gì (tool `remember`) và nạp khi nào (đầu mỗi lượt `run`) là thiết kế, không phải công nghệ.
    Facts mâu thuẫn: nếu `key` trùng thì GHI ĐÈ bản cũ (vd key='gio_nhac_viec').
    """
    label = "LongMemory.SQLite"

    def __init__(self, db_path: str = "todo.db", persistent: bool = True,
                 conn: sqlite3.Connection | None = None):
        self.persistent = persistent
        self.label = f"LongMemory.SQLite({db_path})" if persistent else "LongMemory.FakeMemory"
        self._owns_conn = conn is None
        self.conn = conn if conn is not None else open_sqlite(db_path, persistent=persistent)
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL DEFAULT '',
                fact TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
        self.conn.commit()

    def close(self) -> None:
        if self._owns_conn:
            self.conn.close()

    def _trace(self, op: str, inp, out, t0: float):
        trace.log(f"Tool.{op}", self.label, inp, out, (time.perf_counter() - t0) * 1000)
        return out

    def all(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM memories ORDER BY id").fetchall()

    def forget(self, mem_id: int) -> str:
        cur = self.conn.execute("DELETE FROM memories WHERE id=?", (int(mem_id),))
        self.conn.commit()
        return f"Đã xoá memory #{mem_id}" if cur.rowcount else f"Không tìm thấy memory #{mem_id}"

    def clear(self) -> int:
        cur = self.conn.execute("DELETE FROM memories")
        self.conn.commit()
        return cur.rowcount

    def remember(self, fact: str, key: str = "") -> str:
        t0 = time.perf_counter()
        fact, key = fact.strip(), key.strip()
        if not fact:
            return self._trace("remember", {"fact": fact}, "ERROR: fact rỗng", t0)
        now = datetime.now().isoformat(timespec="seconds")
        if key:
            cur = self.conn.execute("UPDATE memories SET fact=?, created_at=? WHERE key=?", (fact, now, key))
            if cur.rowcount:
                self.conn.commit()
                return self._trace("remember", {"fact": fact, "key": key}, f"Updated memory '{key}': {fact}", t0)
        self.conn.execute("INSERT INTO memories (key, fact, created_at) VALUES (?, ?, ?)", (key, fact, now))
        self.conn.commit()
        return self._trace("remember", {"fact": fact, "key": key}, f"Remembered: {fact}", t0)

    def recall(self, query: str = "") -> str:
        t0 = time.perf_counter()
        q = f"%{query.strip()}%"
        rows = self.conn.execute(
            "SELECT * FROM memories WHERE fact LIKE ? OR key LIKE ? ORDER BY id LIMIT 20", (q, q)).fetchall()
        out = "\n".join(f"- {r['fact']}" for r in rows) or "(no matching memories)"
        return self._trace("recall", {"query": query}, out, t0)

    def as_prompt(self, lang: str = "vi") -> str:
        rows = self.all()
        if not rows:
            return ""
        facts = "\n".join(f"- {r['fact']}" for r in rows)
        if lang == "vi":
            return "\nGhi nhớ dài hạn về người dùng (hãy áp dụng, không hỏi lại những điều đã biết):\n" + facts
        return "\nLong-term memories about the user (apply these without asking again):\n" + facts
