"""Phase 7 - PeerRoom: điều phối 2 agent ngang hàng tự trao đổi (verify / collab) và chốt đáp án."""
import re
from typing import Callable

from ..core.types import VALID_PEER_MODES, Message, PeerTurn, RoomResult, normalize_lang, normalize_peer_mode
from ..memory.short_term import ConversationMemory
from ..observability import trace
from .agent import Agent

_AGREE_RE = re.compile(
    r"^\s*(?:[*_`]+\s*)?\[AGREE\](?:\s*[*_`]+)?(?:[ \t]*:[ \t]*|[ \t]+[\-–—][ \t]+)?\s*",
    re.IGNORECASE,
)


def _parse_agreement(text: str) -> tuple[bool, str]:
    """Tách tiền tố [AGREE] ở đầu câu trả lời (nếu có)."""
    m = _AGREE_RE.match(text or "")
    if not m:
        return False, (text or "").strip()
    return True, (text or "")[m.end():].strip()


def _format_history(history: list[Message]) -> str:
    if not history:
        return ""
    lines = []
    for m in history:
        if isinstance(m.content, str):
            role = "User" if m.role == "user" else "Assistant"
            lines.append(f"- {role}: {m.content}")
    return "\n".join(lines)


def _turn_instruction(mode: str, round_idx: int, speaker_name: str, other_name: str, lang: str) -> str:
    if lang == "vi":
        if mode == "verify":
            if round_idx == 1:
                return (f"Bạn là {speaker_name}. Hãy trả lời trực tiếp câu hỏi của người dùng "
                        f"(dùng tool khi cần kiểm chứng dữ liệu hoặc tính toán). "
                        f"Sau lượt này, {other_name} sẽ kiểm chứng câu trả lời của bạn.")
            if round_idx % 2 == 0:
                return (f"Bạn là {speaker_name} (người kiểm chứng ngang hàng với {other_name}). "
                        f"Hãy tự kiểm tra lại câu trả lời mới nhất của {other_name} (tự gọi tool nếu cần đối chiếu). "
                        f"Nếu thấy sai hoặc thiếu, hãy chỉ rõ để {other_name} sửa. "
                        f"Nếu hoàn toàn chính xác, hãy BẮT ĐẦU câu trả lời bằng đúng thẻ [AGREE] "
                        f"theo sau là câu trả lời cuối cùng gọn gàng cho người dùng.")
            return (f"Bạn là {speaker_name}. Hãy xem góp ý của {other_name}, tự kiểm tra lại bằng tool nếu cần "
                    f"và cập nhật câu trả lời. Nếu bạn đồng thuận với câu trả lời của {other_name}, "
                    f"hãy BẮT ĐẦU bằng đúng thẻ [AGREE] theo sau là câu trả lời cuối cùng cho người dùng.")
        # collab (vi)
        if round_idx == 1:
            return (f"Bạn là {speaker_name}, cùng thảo luận ngang hàng với {other_name}. "
                    f"Hãy phân tích câu hỏi (dùng tool nếu cần) và đưa ra đề xuất câu trả lời để {other_name} cùng góp ý.")
        return (f"Bạn là {speaker_name}, cùng thảo luận ngang hàng với {other_name}. "
                f"Hãy bổ sung, phản biện hoặc hoàn thiện đề xuất mới nhất (dùng tool nếu cần). "
                f"Nếu cả hai đã đạt được câu trả lời chung tốt nhất, hãy BẮT ĐẦU bằng đúng thẻ [AGREE] "
                f"theo sau là câu trả lời cuối cùng cho người dùng.")

    # en / auto
    auto_note = " Reply in the exact same language as the user's question above." if lang == "auto" else ""
    if mode == "verify":
        if round_idx == 1:
            return (f"You are {speaker_name}. Answer the user's question directly (use tools to verify facts or "
                    f"calculations when needed). {other_name} will verify your answer next.{auto_note}")
        if round_idx % 2 == 0:
            return (f"You are {speaker_name} (peer verifier alongside {other_name}). Independently verify "
                    f"{other_name}'s latest answer (call tools to double-check when applicable). "
                    f"If anything is wrong or missing, point it out clearly. "
                    f"If it is accurate and complete, START your reply with [AGREE] followed by the clean final answer.{auto_note}")
        return (f"You are {speaker_name}. Review {other_name}'s feedback, re-check with tools if needed, and refine "
                f"your answer. If you agree with {other_name}'s latest answer, START your reply with [AGREE] "
                f"followed by the clean final answer.{auto_note}")
    if round_idx == 1:
        return (f"You are {speaker_name}, collaborating as an equal peer with {other_name}. "
                f"Analyze the user's question (use tools if needed) and propose an answer for {other_name} to build on.{auto_note}")
    return (f"You are {speaker_name}, collaborating as an equal peer with {other_name}. "
            f"Refine, verify, or improve the latest proposal (use tools if needed). "
            f"If you are satisfied with the joint answer, START your reply with [AGREE] "
            f"followed by the clean final answer.{auto_note}")


class PeerRoom:
    """Điều phối 2 Agent ngang hàng trao đổi luân phiên tới khi đồng thuận ([AGREE]) hoặc chạm max_rounds."""

    def __init__(self, agent_a: Agent, agent_b: Agent, mode: str = "verify", max_rounds: int = 4,
                 memory: ConversationMemory | None = None, lang: str = "vi",
                 on_turn: Callable[[PeerTurn], None] | None = None):
        self.agent_a = agent_a
        self.agent_b = agent_b
        self.mode = normalize_peer_mode(mode)
        self.max_rounds = max(2, int(max_rounds))
        self.memory = memory
        self.lang = normalize_lang(lang)
        self.on_turn = on_turn
        self.llm = agent_a.llm
        self.long_memory = agent_a.long_memory

    def set_lang(self, lang: str) -> str:
        self.lang = normalize_lang(lang)
        self.agent_a.set_lang(self.lang)
        self.agent_b.set_lang(self.lang)
        return self.lang

    def set_mode(self, mode: str) -> str:
        self.mode = normalize_peer_mode(mode)
        return self.mode

    def _build_turn_prompt(self, user_input: str, history_block: str, turns: list[PeerTurn],
                           round_idx: int, speaker: Agent, other: Agent) -> str:
        parts = []
        if history_block:
            parts.append(f"Lịch sử hội thoại trước đó:\n{history_block}"
                         if self.lang == "vi" else f"Previous conversation:\n{history_block}")
        parts.append(f"Câu hỏi của người dùng:\n{user_input}"
                     if self.lang == "vi" else f"User's question:\n{user_input}")
        if turns:
            transcript = "\n".join(f"- {t.speaker} (lượt {t.round}): {t.text}" for t in turns)
            parts.append(f"Trao đổi hiện tại trong phòng:\n{transcript}"
                         if self.lang == "vi" else f"Discussion so far:\n{transcript}")
        parts.append(_turn_instruction(self.mode, round_idx, speaker.name, other.name, self.lang))
        return "\n\n".join(parts)

    def run(self, user_input: str) -> RoomResult:
        trace.reset_step()
        if self.memory:
            history = self.memory.load()
            history_block = _format_history(history)
        else:
            history_block = ""
            trace.log("PeerRoom", "[skipped]", "MemoryShort disabled",
                      "mỗi lượt là hội thoại mới, không có lịch sử")

        turns: list[PeerTurn] = []
        total_steps = 0
        final_answer = ""
        stop_reason = "max_rounds"

        for round_idx in range(1, self.max_rounds + 1):
            speaker = self.agent_a if round_idx % 2 == 1 else self.agent_b
            other = self.agent_b if speaker is self.agent_a else self.agent_a
            prompt = self._build_turn_prompt(user_input, history_block, turns, round_idx, speaker, other)

            res = speaker.run(prompt, reset_trace=False)
            total_steps += res.steps

            raw_text = (res.answer or "").strip()
            other_has_valid = any(t.speaker == other.name and t.stop_reason == "final" and t.text for t in turns)
            if round_idx >= 2 and res.stop_reason == "final" and other_has_valid:
                agreed, cleaned = _parse_agreement(raw_text)
            else:
                # Lượt 1, lượt lỗi (vd empty_response), hoặc khi peer kia chưa có câu trả lời hợp lệ -> không tính [AGREE]
                _, stripped = _parse_agreement(raw_text)
                agreed, cleaned = False, stripped or raw_text

            if agreed:
                last_valid = next((t.text for t in reversed(turns) if t.stop_reason == "final" and t.text), raw_text)
                display_text = cleaned if cleaned else last_valid
            else:
                display_text = cleaned or raw_text
            turn = PeerTurn(
                round=round_idx,
                speaker=speaker.name,
                text=display_text,
                agreed=agreed,
                steps=res.steps,
                stop_reason=res.stop_reason,
            )
            turns.append(turn)
            trace.log("PeerRoom", speaker.name, f"round {round_idx} ({self.mode})",
                      {"agreed": agreed, "steps": res.steps, "stop": res.stop_reason, "text": display_text})
            if self.on_turn:
                self.on_turn(turn)

            if res.stop_reason == "single_shot":
                final_answer = display_text
                stop_reason = "single_shot"
                break
            if agreed:
                final_answer = display_text
                stop_reason = "consensus"
                break
        else:
            valid_turns = [t for t in turns if t.stop_reason == "final" and t.text]
            final_answer = valid_turns[-1].text if valid_turns else (turns[-1].text if turns else "")
            stop_reason = "max_rounds"

        if self.memory:
            self.memory.save([Message("user", user_input), Message("assistant", final_answer)])

        trace.log("CLI", "PeerRoom.run", user_input, {
            "answer": final_answer,
            "rounds": len(turns),
            "steps": total_steps,
            "stop": stop_reason,
        })
        return RoomResult(final_answer, total_steps, stop_reason, turns)


__all__ = ["PeerRoom", "PeerTurn", "RoomResult", "VALID_PEER_MODES", "normalize_peer_mode"]
