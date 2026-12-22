"""Phase 3 - Agent loop: LLM -> (tool_call? chạy tool, append kết quả) -> LLM -> ... -> câu trả lời cuối."""
from dataclasses import dataclass, field
from datetime import date

from . import agent_trace
from .llm.base import LLMClient, Message
from .memory import ConversationMemory, LongMemory
from .tools import ToolRegistry, normalize_tool_policy

VALID_LANGS = ("vi", "en", "auto")

_WEEKDAYS_VI = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
_WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

SYSTEM_PROMPTS = {
    "vi": ("Bạn là trợ lý hữu ích. Khi cần thông tin, tính toán hoặc thao tác TODO, hãy dùng tool được cung cấp "
           "thay vì đoán hay bịa ID. Mặc định trả lời bằng tiếng Việt, trừ khi người dùng yêu cầu rõ ràng bằng "
           "ngôn ngữ khác."),
    "en": ("You are a helpful assistant. When you need information, calculations, or TODO operations, use the provided "
           "tools instead of guessing or making up IDs. Reply in English by default (even if tool outputs or "
           "descriptions are in another language), unless the user explicitly asks for another language."),
    "auto": ("You are a helpful assistant. When you need information, calculations, or TODO operations, use the "
             "provided tools instead of guessing or making up IDs. Always reply in the exact same language as the "
             "user's latest message, regardless of the language of tool outputs or descriptions."),
}
SYSTEM = SYSTEM_PROMPTS["vi"]

_MEMORY_HINTS = {
    "vi": "\nKhi người dùng nói điều gì cần nhớ lâu dài (sở thích, thói quen), hãy gọi tool remember.",
    "en": "\nWhen the user shares something worth remembering long-term (preferences, habits), call the remember tool.",
    "auto": "\nWhen the user shares something worth remembering long-term (preferences, habits), call the remember tool.",
}

_TURN_LANG_REMINDERS = {
    "en": "\n[Language rule: reply in English unless the user explicitly asked for another language.]",
    "vi": "\n[Quy tắc ngôn ngữ: trả lời bằng tiếng Việt trừ khi người dùng yêu cầu rõ ràng ngôn ngữ khác.]",
}


def _with_lang_reminder(messages: list[Message], lang: str) -> list[Message]:
    """Gắn nhắc ngôn ngữ vào lượt user hiện tại khi gửi LLM (không sửa lịch sử lưu trong memory)."""
    reminder = _TURN_LANG_REMINDERS.get(lang)
    if not reminder:
        return messages
    out = list(messages)
    for i in range(len(out) - 1, -1, -1):
        if out[i].role == "user" and isinstance(out[i].content, str):
            out[i] = Message("user", out[i].content + reminder)
            break
    return out


def normalize_lang(lang: str | None) -> str:
    val = (lang or "vi").strip().lower()
    if val not in VALID_LANGS:
        raise ValueError(f"Ngôn ngữ không hợp lệ: '{lang}'. Chọn một trong: {', '.join(VALID_LANGS)}")
    return val


def default_system(lang: str = "vi") -> str:
    lang = normalize_lang(lang)
    today = date.today()
    if lang == "vi":
        return f"{SYSTEM_PROMPTS['vi']}\nHôm nay là {_WEEKDAYS_VI[today.weekday()]}, ngày {today.isoformat()}."
    return f"{SYSTEM_PROMPTS[lang]}\nToday is {_WEEKDAYS_EN[today.weekday()]}, {today.isoformat()}."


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
                 long_memory: LongMemory | None = None, lang: str = "vi", name: str = "Agent",
                 tool_policy: str = "strict"):
        self.llm, self.tools, self.loop, self.max_steps = llm, tools, loop, max_steps
        self.memory = memory  # None = short-term memory TẮT
        self.long_memory = long_memory  # None = long-term memory TẮT
        self._custom_system = system
        self.lang = normalize_lang(lang)
        self.name = name
        self.tool_policy = normalize_tool_policy(tool_policy)
        self.system = system if system is not None else default_system(self.lang)

    def set_lang(self, lang: str) -> str:
        self.lang = normalize_lang(lang)
        if self._custom_system is None:
            self.system = default_system(self.lang)
        return self.lang

    def run(self, user_input: str, reset_trace: bool = True) -> AgentResult:
        if reset_trace:
            agent_trace.reset_step()
        base_system = self.system
        extra = ""
        if self.tool_policy == "strict" and self.tools:
            policy = self.tools.policy_prompt(lang=self.lang)
            if policy:
                extra += policy
        if self.long_memory:  # nạp facts đã lưu vào system prompt
            facts = self.long_memory.as_prompt(lang=self.lang)
            agent_trace.log(self.name, self.long_memory.label, "load facts", facts.strip() or "(chưa có ký ức)")
            hint = (_MEMORY_HINTS[self.lang]
                    if self.tools and "remember" in self.tools.names() else "")
            extra += hint + facts
        else:
            agent_trace.log(self.name, "[skipped]", "MemoryLong disabled", "không nạp facts, không có remember/recall")
        self.system = base_system + extra
        try:
            return self._run_turn(user_input, log_cli=reset_trace)
        finally:
            self.system = base_system

    def _run_turn(self, user_input: str, log_cli: bool = True) -> AgentResult:
        if self.memory:
            history = self.memory.load()
        else:
            history = []
            if log_cli:
                agent_trace.log(self.name, "[skipped]", "MemoryShort disabled", "mỗi lượt là hội thoại mới, không có lịch sử")
        res = self._run(user_input, history)
        if self.memory:
            self.memory.save(res.messages[len(history):])
        if log_cli:
            agent_trace.log("CLI", f"{self.name}.run", user_input, {"answer": res.answer, "steps": res.steps,
                                                                    "stop": res.stop_reason})
        return res

    def _run(self, user_input: str, history: list[Message]) -> AgentResult:
        messages = history + [Message("user", user_input)]
        specs = self.tools.specs() if self.tools else None
        seen: dict = {}  # (tool, args) -> (result, số lần lặp liên tiếp cùng kết quả)

        for step in range(1, self.max_steps + 1):
            resp = self.llm.chat(_with_lang_reminder(messages, self.lang),
                                 system=self.system, tools=specs, caller=self.name)

            if not resp.tool_calls:  # LLM không đòi tool nữa => câu trả lời cuối
                messages.append(Message("assistant", resp.text))
                return AgentResult(resp.text, step, "final", messages)

            if not self.loop:  # Loop TẮT: chỉ in ý định, không chạy
                agent_trace.log(self.name, "[skipped]", "loop disabled",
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
                out = self.tools.dispatch(c, caller=self.name)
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
