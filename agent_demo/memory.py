"""Phase 5 - Short-term memory = chính danh sách `messages` của hội thoại, được giữ giữa các lượt.

Context window hữu hạn => phải cắt (trim). Quy tắc quan trọng: cắt theo TRỌN LƯỢT (turn), không bao giờ
cắt giữa cặp tool_use/tool_result (nếu không API sẽ báo lỗi 400).
"""
import json

from . import agent_trace
from .llm.base import Message


def estimate_tokens(m: Message) -> int:
    """Ước lượng thô: ~4 ký tự / token."""
    raw = m.content if isinstance(m.content, str) else json.dumps(m.content, ensure_ascii=False, default=str)
    return len(raw) // 4 + 4


def _is_turn_start(m: Message) -> bool:
    """Đầu một lượt = message user mang văn bản thật của người dùng (không phải tool_result)."""
    return m.role == "user" and isinstance(m.content, str)


class ConversationMemory:
    def __init__(self, max_tokens: int = 4000):
        self.max_tokens = max_tokens
        self.messages: list[Message] = []

    def tokens(self) -> int:
        return sum(estimate_tokens(m) for m in self.messages)

    def load(self, caller: str = "Agent") -> list[Message]:
        """Trả về bản sao lịch sử (sau khi trim) để đưa vào prompt."""
        self.trim(caller)
        out = list(self.messages)
        agent_trace.log(caller, "Memory.load", {"max_tokens": self.max_tokens},
                        f"{len(out)} messages (~{self.tokens()} tokens)")
        return out

    def save(self, new_messages: list[Message], caller: str = "Agent") -> None:
        self.messages.extend(new_messages)
        agent_trace.log(caller, "Memory.save", f"+{len(new_messages)} messages",
                        f"total {len(self.messages)} messages (~{self.tokens()} tokens)")
        self.trim(caller)

    def trim(self, caller: str = "Agent") -> int:
        """Bỏ các lượt cũ nhất cho tới khi vừa ngân sách; luôn giữ lại ít nhất 1 lượt gần nhất."""
        dropped = 0
        while self.tokens() > self.max_tokens:
            starts = [i for i, m in enumerate(self.messages) if _is_turn_start(m)]
            if len(starts) <= 1:
                break
            cut = starts[1]  # bỏ trọn lượt đầu tiên
            dropped += cut
            del self.messages[:cut]
        if dropped:
            agent_trace.log(caller, "Memory.trim", {"budget": self.max_tokens},
                            f"trimmed {dropped} messages (còn {len(self.messages)})")
        return dropped

    def clear(self) -> None:
        self.messages.clear()


# ---------- Phase 6 - Long-term memory ----------
import sqlite3  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402


class LongMemory:
    """Long-term memory = facts lưu NGOÀI tiến trình (bảng `memories` trong SQLite), nạp lại vào system prompt.

    Ghi gì (tool `remember`) và nạp khi nào (đầu mỗi lượt `run`) là thiết kế, không phải công nghệ.
    Facts mâu thuẫn: nếu `key` trùng thì GHI ĐÈ bản cũ (vd key='gio_nhac_viec').
    """
    label = "LongMemory.SQLite"

    def __init__(self, db_path: str = "todo.db", persistent: bool = True):
        self.persistent = persistent
        self.label = f"LongMemory.SQLite({db_path})" if persistent else "LongMemory.FakeMemory"
        self.conn = sqlite3.connect(db_path if persistent else ":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL DEFAULT '',
                fact TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def _trace(self, op: str, inp, out, t0: float):
        agent_trace.log(f"Tool.{op}", self.label, inp, out, (time.perf_counter() - t0) * 1000)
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


def register_memory_tools(registry, mem: LongMemory) -> None:
    def remember(fact: str, key: str = "") -> str:
        """Save a long-term fact or user preference to remember across future sessions (e.g., preferred reminder time).
        Only store durable information, not temporary details.

        Args:
            fact: concise description, e.g. 'User prefers reminders at 8am'
            key: short label used to overwrite when info changes, e.g. 'reminder_time' (optional)
        """
        return mem.remember(fact, key)

    def recall(query: str = "") -> str:
        """Search long-term memories saved about the user.

        Args:
            query: keyword to search for (leave empty to list all)
        """
        return mem.recall(query)

    registry.register(remember)
    registry.register(recall)
