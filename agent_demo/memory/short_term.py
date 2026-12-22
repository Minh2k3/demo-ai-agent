"""Phase 5 - Short-term memory = chính danh sách `messages` của hội thoại, được giữ giữa các lượt.

Context window hữu hạn => phải cắt (trim). Quy tắc quan trọng: cắt theo TRỌN LƯỢT (turn), không bao giờ
cắt giữa cặp tool_use/tool_result (nếu không API sẽ báo lỗi 400).
"""
import json

from ..core.types import Message
from ..observability import trace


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
        trace.log(caller, "Memory.load", {"max_tokens": self.max_tokens},
                  f"{len(out)} messages (~{self.tokens()} tokens)")
        return out

    def save(self, new_messages: list[Message], caller: str = "Agent") -> None:
        self.messages.extend(new_messages)
        trace.log(caller, "Memory.save", f"+{len(new_messages)} messages",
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
            trace.log(caller, "Memory.trim", {"budget": self.max_tokens},
                      f"trimmed {dropped} messages (còn {len(self.messages)})")
        return dropped

    def clear(self) -> None:
        self.messages.clear()
