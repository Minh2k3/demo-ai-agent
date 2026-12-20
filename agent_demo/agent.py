"""Phase 3 - Agent loop: LLM -> (tool_call? chạy tool, append kết quả) -> LLM -> ... -> câu trả lời cuối."""
from dataclasses import dataclass, field
from datetime import date

from . import agent_trace
from .llm.base import LLMClient, Message
from .memory import ConversationMemory, LongMemory
from .tools import ToolRegistry

_WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
SYSTEM = ("Bạn là trợ lý hữu ích. Khi cần thông tin, tính toán hoặc thao tác TODO, hãy dùng tool được cung cấp "
          "thay vì đoán hay bịa ID. Khi đã đủ thông tin thì trả lời ngắn gọn bằng tiếng Việt.")


def default_system() -> str:
    today = date.today()
    return f"{SYSTEM}\nHôm nay là {_WEEKDAYS[today.weekday()]}, ngày {today.isoformat()}."


@dataclass
class AgentResult:
    answer: str
    steps: int
    stop_reason: str  # final | max_steps | loop_detected | single_shot
    messages: list = field(default_factory=list)


class Agent:
    """Các thành phần được TIÊM vào; None = thành phần TẮT (không có nhánh ngầm)."""

    def __init__(self, llm: LLMClient, tools: ToolRegistry | None = None, loop: bool = True,
                 max_steps: int = 8, system: str | None = None, memory: ConversationMemory | None = None,
                 long_memory: LongMemory | None = None):
        self.llm, self.tools, self.loop, self.max_steps = llm, tools, loop, max_steps
        self.memory = memory  # None = short-term memory TẮT
        self.long_memory = long_memory  # None = long-term memory TẮT
        self.system = system if system is not None else default_system()

    def run(self, user_input: str) -> AgentResult:
        agent_trace.reset_step()
        base_system = self.system
        if self.long_memory:  # nạp facts đã lưu vào system prompt
            facts = self.long_memory.as_prompt()
            agent_trace.log("Agent", self.long_memory.label, "load facts", facts.strip() or "(chưa có ký ức)")
            hint = ("\nKhi người dùng nói điều gì cần nhớ lâu dài (sở thích, thói quen), hãy gọi tool remember."
                    if self.tools and "remember" in self.tools.names() else "")
            self.system = base_system + hint + facts
        else:
            agent_trace.log("Agent", "[skipped]", "MemoryLong disabled", "không nạp facts, không có remember/recall")
        try:
            return self._run_turn(user_input)
        finally:
            self.system = base_system

    def _run_turn(self, user_input: str) -> AgentResult:
        if self.memory:
            history = self.memory.load()
        else:
            history = []
            agent_trace.log("Agent", "[skipped]", "MemoryShort disabled", "mỗi lượt là hội thoại mới, không có lịch sử")
        res = self._run(user_input, history)
        if self.memory:
            self.memory.save(res.messages[len(history):])
        agent_trace.log("CLI", "Agent.run", user_input, {"answer": res.answer, "steps": res.steps,
                                                          "stop": res.stop_reason})
        return res

    def _run(self, user_input: str, history: list[Message]) -> AgentResult:
        messages = history + [Message("user", user_input)]
        specs = self.tools.specs() if self.tools else None
        seen: dict = {}  # (tool, args) -> (result, số lần lặp liên tiếp cùng kết quả)

        for step in range(1, self.max_steps + 1):
            resp = self.llm.chat(messages, system=self.system, tools=specs, caller="Agent")

            if not resp.tool_calls:  # LLM không đòi tool nữa => câu trả lời cuối
                messages.append(Message("assistant", resp.text))
                return AgentResult(resp.text, step, "final", messages)

            if not self.loop:  # Loop TẮT: chỉ in ý định, không chạy
                agent_trace.log("Agent", "[skipped]", "loop disabled",
                                [(c.name, c.arguments) for c in resp.tool_calls])
                txt = (resp.text or "LLM đề xuất: " + "; ".join(f"{c.name}({c.arguments})" for c in resp.tool_calls)) \
                    + "  [chưa thực thi: --loop=off]"
                messages.append(Message("assistant", txt))  # giữ vai luân phiên user/assistant cho memory
                return AgentResult(txt, step, "single_shot", messages)

            # 1) ghi lại ý định của assistant (BẮT BUỘC trước khi ghi kết quả)
            blocks = ([{"type": "text", "text": resp.text}] if resp.text else []) + [
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments, "meta": c.meta}
                for c in resp.tool_calls]
            messages.append(Message("assistant", blocks))

            # 2) CODE của ta chạy tool, ghi kết quả (lỗi cũng thành text để LLM tự sửa)
            results, looping = [], False
            for c in resp.tool_calls:
                out = self.tools.dispatch(c, caller="Agent")
                key = (c.name, repr(sorted(c.arguments.items())))
                prev = seen.get(key)
                n = prev[1] + 1 if prev and prev[0] == out else 1
                seen[key] = (out, n)
                looping |= n >= 3
                results.append({"type": "tool_result", "tool_use_id": c.id, "name": c.name, "content": out})
            messages.append(Message("user", results))
            if looping:
                msg = "Dừng: LLM lặp lại cùng một lời gọi tool với cùng kết quả."
                messages.append(Message("assistant", msg))
                return AgentResult(msg, step, "loop_detected", messages)

        msg = f"Dừng: chạm giới hạn max_steps={self.max_steps} mà chưa có câu trả lời cuối."
        messages.append(Message("assistant", msg))
        return AgentResult(msg, self.max_steps, "max_steps", messages)
