"""Phase 5: Short-term memory.

  python -m tests.p5_memory            # THẬT: "Thêm việc mua sữa" -> "Xoá việc đó đi" (memory ON vs OFF)
  python -m tests.p5_memory --offline  # LLM giả: lịch sử có/không được gửi, trim theo trọn lượt
"""
import sys
import tempfile
from pathlib import Path

from agent_demo.runtime.agent import Agent
from agent_demo.llm.base import LLMClient, LLMResponse, Message, make_client
from agent_demo.memory import ConversationMemory
from agent_demo.tools import ToolCall, build_registry
from agent_demo.world.todo import TodoWorld


class ScriptedLLM(LLMClient):
    name = "scripted"

    def __init__(self, script):
        super().__init__("fake")
        self.script, self.i, self.seen = script, 0, []

    def _call(self, messages, system, tools):
        self.seen.append(list(messages))
        r = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return r


def _orphan_check(msgs):
    """Đầu danh sách phải là user text thật; mọi tool_result phải có tool_use ngay trước đó."""
    assert msgs and msgs[0].role == "user" and isinstance(msgs[0].content, str), msgs[:1]
    for i, m in enumerate(msgs):
        if isinstance(m.content, list) and any(b["type"] == "tool_result" for b in m.content):
            assert i > 0 and isinstance(msgs[i - 1].content, list) and any(
                b["type"] == "tool_use" for b in msgs[i - 1].content), f"tool_result mồ côi tại {i}"


def offline():
    # 1) Memory ON: lượt 2 thấy lịch sử lượt 1. Memory OFF: chỉ thấy 1 message.
    llm = ScriptedLLM([LLMResponse("Chào An"), LLMResponse("Bạn là An")])
    a = Agent(llm, None, memory=ConversationMemory())
    a.run("Tên tôi là An"); a.run("Tên tôi là gì?")
    assert [m.role for m in llm.seen[1]] == ["user", "assistant", "user"], llm.seen[1]

    llm = ScriptedLLM([LLMResponse("Chào An"), LLMResponse("Không biết")])
    a = Agent(llm, None, memory=None)
    a.run("Tên tôi là An"); a.run("Tên tôi là gì?")
    assert len(llm.seen[1]) == 1, "memory OFF mà vẫn gửi lịch sử!"

    # 2) Lịch sử có tool_use/tool_result được lưu và gửi lại nguyên vẹn
    reg = build_registry(["calc"])
    tc = LLMResponse("", [ToolCall("1", "calculator", {"expression": "2+2"})])
    llm = ScriptedLLM([tc, LLMResponse("Bằng 4"), LLMResponse("Vẫn là 4")])
    a = Agent(llm, reg, memory=ConversationMemory())
    a.run("2+2?"); a.run("nhắc lại")
    assert [m.role for m in llm.seen[2]] == ["user", "assistant", "user", "assistant", "user"], llm.seen[2]

    # 3) trim: ngân sách rất nhỏ -> bỏ trọn lượt cũ, không để tool_result mồ côi, luôn giữ ≥ 1 lượt
    llm = ScriptedLLM([tc, LLMResponse("Bằng 4")] * 6)
    mem = ConversationMemory(max_tokens=30)
    a = Agent(llm, reg, memory=mem)
    for i in range(4):
        a.run(f"câu hỏi số {i} " + "x" * 40)
    _orphan_check(mem.messages)
    assert mem.messages[0].content.startswith("câu hỏi số 3"), mem.messages[0].content
    # nhìn từ phía LLM: không lần gọi nào nhận lịch sử bắt đầu bằng tool_result
    for seen in llm.seen:
        _orphan_check(seen)

    # 4) clear()
    mem.clear(); assert mem.messages == []

    # 5) Ghép với World: lượt 1 thêm việc, lượt 2 "xoá việc đó" -> LLM nhìn thấy id ở lượt trước
    with tempfile.TemporaryDirectory() as tmp:
        w = TodoWorld(db_path=str(Path(tmp) / "t.db"), out_dir=str(Path(tmp) / "out"))
        reg = build_registry(["todo"], world=w)
        llm = ScriptedLLM([
            LLMResponse("", [ToolCall("a", "add_todo", {"title": "mua sữa", "due": "2026-12-21"})]),
            LLMResponse("Đã thêm #1"),
            LLMResponse("", [ToolCall("b", "delete_todo", {"todo_id": 1})]),
            LLMResponse("Đã xoá"),
        ])
        a = Agent(llm, reg, memory=ConversationMemory())
        a.run("Thêm việc mua sữa ngày mai"); a.run("Xoá việc đó đi")
        assert "Created todo #1" in str(llm.seen[2]), "lượt 2 phải thấy kết quả tool của lượt 1"
        assert w.conn.execute("SELECT COUNT(*) FROM todos").fetchone()[0] == 0
        w.close()
    print("\nP5 offline OK")


def _scenario(llm, memory_on: bool):
    tmp = tempfile.mkdtemp()
    w = TodoWorld(db_path=str(Path(tmp) / "t.db"), out_dir=str(Path(tmp) / "out"))
    reg = build_registry(["todo"], world=w)
    a = Agent(llm, reg, memory=ConversationMemory() if memory_on else None, max_steps=8)
    r1 = a.run("Thêm việc 'mua sữa' hạn ngày mai")
    print(f"\n-> Lượt 1: {r1.answer}")
    r2 = a.run("Xoá việc đó đi")
    print(f"\n-> Lượt 2: {r2.answer}")
    left = [r["title"] for r in w.conn.execute("SELECT title FROM todos")]
    w.close()
    return left


def real():
    llm = make_client()
    print("=== Memory ON ===")
    left = _scenario(llm, True)
    print("Todo còn lại:", left)
    assert not any("sữa" in t.lower() for t in left), "Memory ON mà không xoá được 'việc đó'"
    print("\n=== Memory OFF (kỳ vọng: agent không biết 'việc đó' là gì) ===")
    left = _scenario(llm, False)
    print("Todo còn lại:", left)
    print("(Quan sát: ở lượt 2 trace chỉ có 1 message user -> LLM stateless; nó vẫn xoá được vì tự gọi list_todos "
          "để tìm lại từ World - trạng thái nằm ở DB chứ không phải trong memory.)")

    print("\n=== Kiểm thử thuần túy hội thoại (không tool, không World) ===")
    for on in (True, False):
        a = Agent(llm, None, memory=ConversationMemory() if on else None)
        a.run("Tên tôi là An. Hãy chào ngắn gọn.")
        r = a.run("Tên tôi là gì?")
        print(f"memory {'ON ' if on else 'OFF'} -> {r.answer[:100]!r}")
        if on:
            assert "An" in r.answer, "Memory ON mà không nhớ tên"
    print("\nP5 OK")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
