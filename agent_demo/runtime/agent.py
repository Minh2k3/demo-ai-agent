"""Phase 3 - Agent loop: LLM -> (tool_call? chạy tool, append kết quả) -> LLM -> ... -> câu trả lời cuối."""
from ..core.types import AgentResult, Message, normalize_lang, normalize_tool_policy
from ..llm.base import LLMClient
from ..memory.long_term import LongMemory
from ..memory.short_term import ConversationMemory
from ..observability import trace
from ..tools.registry import ToolRegistry
from .prompts import MEMORY_HINTS, default_system, with_lang_reminder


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

    def _effective_system(self) -> str:
        extra = ""
        if self.tool_policy == "strict" and self.tools:
            policy = self.tools.policy_prompt(lang=self.lang)
            if policy:
                extra += policy
        if self.long_memory:  # nạp facts đã lưu vào system prompt
            facts = self.long_memory.as_prompt(lang=self.lang)
            trace.log(self.name, self.long_memory.label, "load facts", facts.strip() or "(chưa có ký ức)")
            hint = (MEMORY_HINTS[self.lang]
                    if self.tools and "remember" in self.tools.names() else "")
            extra += hint + facts
        else:
            trace.log(self.name, "[skipped]", "MemoryLong disabled", "không nạp facts, không có remember/recall")
        return self.system + extra

    def run(self, user_input: str, reset_trace: bool = True) -> AgentResult:
        if reset_trace:
            trace.reset_step()
        effective_system = self._effective_system()
        return self._run_turn(user_input, effective_system, log_cli=reset_trace)

    def _run_turn(self, user_input: str, effective_system: str, log_cli: bool = True) -> AgentResult:
        if self.memory:
            history = self.memory.load()
        else:
            history = []
            if log_cli:
                trace.log(self.name, "[skipped]", "MemoryShort disabled", "mỗi lượt là hội thoại mới, không có lịch sử")
        res = self._run(user_input, history, effective_system)
        if self.memory:
            self.memory.save(res.messages[len(history):])
        if log_cli:
            trace.log("CLI", f"{self.name}.run", user_input, {"answer": res.answer, "steps": res.steps,
                                                              "stop": res.stop_reason})
        return res

    def _run(self, user_input: str, history: list[Message], effective_system: str) -> AgentResult:
        messages = history + [Message("user", user_input)]
        specs = self.tools.specs() if self.tools else None
        seen: dict = {}  # (tool, args) -> (result, số lần lặp liên tiếp cùng kết quả)

        for step in range(1, self.max_steps + 1):
            resp = self.llm.chat(with_lang_reminder(messages, self.lang),
                                 system=effective_system, tools=specs, caller=self.name)

            if not resp.tool_calls:  # LLM không đòi tool nữa => câu trả lời cuối
                if not (resp.text or "").strip():
                    reason = resp.stop_reason or "empty_response"
                    msg = (f"[Lỗi: LLM không trả về nội dung (stop={reason})]"
                           if self.lang == "vi" else f"[Error: LLM returned empty response (stop={reason})]")
                    messages.append(Message("assistant", msg))
                    return AgentResult(msg, step, "empty_response", messages)
                messages.append(Message("assistant", resp.text))
                return AgentResult(resp.text, step, "final", messages)

            if not self.loop:  # Loop TẮT: chỉ in ý định, không chạy
                trace.log(self.name, "[skipped]", "loop disabled",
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
