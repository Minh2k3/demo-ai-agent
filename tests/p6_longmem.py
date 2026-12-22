"""Phase 6: Long-term memory.

  python -m tests.p6_longmem            # THẬT: phiên 1 "nhớ 8h sáng" -> phiên 2 (process/agent mới) ON vs OFF
  python -m tests.p6_longmem --offline  # LLM giả: lưu/nạp facts, ghi đè theo key, flag tắt thật sự tắt
"""
import sys
import tempfile
from pathlib import Path

from agent_demo.runtime.agent import Agent
from agent_demo.llm.base import LLMClient, LLMResponse, make_client
from agent_demo.memory import ConversationMemory, LongMemory
from agent_demo.tools import ToolCall, build_registry


class ScriptedLLM(LLMClient):
    name = "scripted"

    def __init__(self, script):
        super().__init__("fake")
        self.script, self.i, self.systems = script, 0, []

    def _call(self, messages, system, tools):
        self.systems.append((system, [t.name for t in tools] if tools else None))
        r = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return r


def offline():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "t.db")
        # Phiên 1: agent gọi remember
        lm = LongMemory(db)
        reg = build_registry(["memory"], long_memory=lm)
        assert sorted(reg.names()) == ["recall", "remember"]
        llm = ScriptedLLM([
            LLMResponse("", [ToolCall("1", "remember", {"fact": "Thích nhắc việc lúc 8h sáng", "key": "gio"})]),
            LLMResponse("Đã nhớ")])
        Agent(llm, reg, long_memory=lm).run("Tôi thích nhắc việc lúc 8h sáng, hãy nhớ nhé")
        assert "8h sáng" not in llm.systems[0][0], "phiên 1 chưa có facts"
        lm.close()

        # Phiên 2 (kết nối mới = process mới), ON: facts nằm trong system prompt
        lm2 = LongMemory(db)
        llm = ScriptedLLM([LLMResponse("Sẽ nhắc lúc 8h")])
        Agent(llm, build_registry(["memory"], long_memory=lm2), long_memory=lm2).run("Nhắc tôi nộp báo cáo")
        assert "8h sáng" in llm.systems[0][0], llm.systems[0][0]

        # Ghi đè theo key
        lm2.remember("Thích nhắc việc lúc 9h sáng", key="gio")
        rows = lm2.all()
        assert len(rows) == 1 and "9h" in rows[0]["fact"], [dict(r) for r in rows]
        assert "9h" in lm2.recall("nhắc") and "8h" not in lm2.recall("nhắc")
        assert lm2.remember("  ").startswith("ERROR")
        lm2.close()

        # OFF: không nạp facts, không có tool remember/recall
        llm = ScriptedLLM([LLMResponse("Mấy giờ nhắc?")])
        Agent(llm, build_registry(["calc"]), long_memory=None).run("Nhắc tôi nộp báo cáo")
        system, tool_names = llm.systems[0]
        assert "8h" not in system and "9h" not in system and "remember" not in (tool_names or [])
        try:
            build_registry(["memory"], long_memory=None)
            raise SystemExit("phải lỗi khi memory tool mà không có LongMemory")
        except ValueError:
            pass
    print("\nP6 offline OK")


def _session(llm, db, on: bool, text: str):
    lm = LongMemory(db) if on else None
    reg = build_registry(["time", "memory"] if on else ["time"], long_memory=lm)
    a = Agent(llm, reg, memory=ConversationMemory(), long_memory=lm)
    r = a.run(text)
    print(f"\n-> {r.answer}")
    if lm:
        lm.close()
    return r


def real():
    llm = make_client()
    for on in (True, False):
        print(f"\n=== Long-term memory {'ON' if on else 'OFF'} ===")
        db = str(Path(tempfile.mkdtemp()) / "t.db")
        print("--- Phiên 1 ---")
        _session(llm, db, True, "Tôi thích nhắc việc lúc 8h sáng, hãy nhớ nhé")
        print("--- Phiên 2 (agent mới, short-term trống) ---")
        r = _session(llm, db, on, "Hãy nhắc tôi nộp báo cáo, nhắc lúc mấy giờ?")
        if on:
            assert "8" in r.answer, "ON mà không dùng 8h"
    print("\nP6 OK (OFF kỳ vọng: agent hỏi lại giờ nhắc)")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
