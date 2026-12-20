"""Phase 7: Peer-to-peer multi-agent (PeerRoom).

  uv run python -m tests.p7_peers            # THẬT với LLM_PROVIDER (+ PEER_PROVIDER nếu có)
  uv run python -m tests.p7_peers --offline  # LLM giả có kịch bản
"""
from agent_demo import agent_trace
from agent_demo.agent import Agent
from agent_demo.llm.base import LLMClient, LLMResponse
from agent_demo.memory import ConversationMemory
from agent_demo.peer_room import PeerRoom, normalize_peer_mode
from agent_demo.tools import ToolCall, build_registry


class ScriptedLLM(LLMClient):
    name = "scripted"

    def __init__(self, script, callers=None, seen=None, model="fake"):
        super().__init__(model)
        self.script = script
        self.i = 0
        self.callers = callers if callers is not None else []
        self.seen = seen if seen is not None else []

    def chat(self, messages, system=None, tools=None, caller="Caller"):
        self.callers.append(caller)
        return super().chat(messages, system=system, tools=tools, caller=caller)

    def _call(self, messages, system, tools):
        self.seen.append((list(messages), system, [t.name for t in tools] if tools else None))
        r = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return r


def test_agent_identity():
    default_callers = []
    default_llm = ScriptedLLM([LLMResponse("hi")], callers=default_callers)
    default_agent = Agent(default_llm)
    assert default_agent.name == "Agent"
    assert default_agent.run("ping").answer == "hi"
    assert default_callers == ["Agent"]

    callers = []
    llm = ScriptedLLM([LLMResponse("hello"), LLMResponse("world")], callers=callers)
    a = Agent(llm, name="AgentA")
    assert a.name == "AgentA"
    agent_trace.reset_step()
    r1 = a.run("q1", reset_trace=False)
    step_after_first = agent_trace._step
    r2 = a.run("q2", reset_trace=False)
    assert r1.answer == "hello" and r2.answer == "world"
    assert callers == ["AgentA", "AgentA"]
    assert agent_trace._step > step_after_first


def test_verify_consensus_round2():
    llm_a = ScriptedLLM([LLMResponse("42")])
    llm_b = ScriptedLLM([LLMResponse("[AGREE] 42 là chính xác.")])
    seen_turns = []
    room = PeerRoom(
        Agent(llm_a, name="AgentA"),
        Agent(llm_b, name="AgentB"),
        mode="verify",
        max_rounds=4,
        on_turn=seen_turns.append,
    )
    res = room.run("6 nhân 7 bằng mấy?")
    assert res.stop_reason == "consensus", res
    assert len(res.turns) == 2 and len(seen_turns) == 2
    assert res.answer == "42 là chính xác.", res.answer
    assert seen_turns[0].speaker == "AgentA" and not seen_turns[0].agreed
    assert seen_turns[1].speaker == "AgentB" and seen_turns[1].agreed


def test_critique_revise_consensus():
    llm_a = ScriptedLLM([LLMResponse("10"), LLMResponse("Xin lỗi, đáp án là 12")])
    llm_b = ScriptedLLM([LLMResponse("Sai rồi, phải là 12"), LLMResponse("[AGREE] Đúng rồi, đáp án là 12")])
    room = PeerRoom(Agent(llm_a, name="AgentA"), Agent(llm_b, name="AgentB"), mode="verify", max_rounds=4)
    res = room.run("5 + 7 = ?")
    assert res.stop_reason == "consensus", res
    assert len(res.turns) == 4
    assert res.answer == "Đúng rồi, đáp án là 12", res.answer


def test_agree_empty_fallback():
    llm_a = ScriptedLLM([LLMResponse("Kết quả là 99")])
    llm_b = ScriptedLLM([LLMResponse("[AGREE]   ")])
    room = PeerRoom(Agent(llm_a, name="AgentA"), Agent(llm_b, name="AgentB"), mode="verify", max_rounds=4)
    res = room.run("99?")
    assert res.stop_reason == "consensus", res
    assert res.answer == "Kết quả là 99", res.answer


def test_round1_agree_ignored():
    llm_a = ScriptedLLM([LLMResponse("[AGREE] 5")])
    llm_b = ScriptedLLM([LLMResponse("[AGREE] Xác nhận 5")])
    room = PeerRoom(Agent(llm_a, name="AgentA"), Agent(llm_b, name="AgentB"), mode="verify", max_rounds=4)
    res = room.run("2 + 3?")
    assert len(res.turns) == 2, res.turns
    assert res.turns[0].agreed is False
    assert res.turns[1].agreed is True
    assert res.stop_reason == "consensus"


def test_max_rounds_cutoff_and_clamp():
    llm_a = ScriptedLLM([LLMResponse("Ý kiến A")])
    llm_b = ScriptedLLM([LLMResponse("Ý kiến B")])
    room = PeerRoom(Agent(llm_a, name="AgentA"), Agent(llm_b, name="AgentB"), mode="collab", max_rounds=1)
    assert room.max_rounds == 2
    res = room.run("Thảo luận")
    assert len(res.turns) == 2
    assert res.stop_reason == "max_rounds", res
    assert res.answer == "Ý kiến B", res.answer


def test_collab_mode_and_shared_tools():
    reg = build_registry(["calc"])
    llm_a = ScriptedLLM([
        LLMResponse("", [ToolCall("1", "calculator", {"expression": "6*7"})]),
        LLMResponse("42"),
    ])
    llm_b = ScriptedLLM([
        LLMResponse("", [ToolCall("2", "calculator", {"expression": "6*7"})]),
        LLMResponse("**[AGREE]**: 42"),
    ])
    room = PeerRoom(
        Agent(llm_a, tools=reg, name="AgentA"),
        Agent(llm_b, tools=reg, name="AgentB"),
        mode="collab",
        max_rounds=4,
    )
    res = room.run("Tính 6*7")
    assert res.stop_reason == "consensus", res
    assert res.steps == 4, res.steps
    assert res.answer == "42", res.answer


def test_room_memory():
    mem = ConversationMemory()
    llm_a = ScriptedLLM([LLMResponse("Chào Minh"), LLMResponse("Tên bạn là Minh")])
    llm_b = ScriptedLLM([LLMResponse("[AGREE] Chào Minh"), LLMResponse("[AGREE] Tên bạn là Minh")])
    room = PeerRoom(Agent(llm_a, name="AgentA"), Agent(llm_b, name="AgentB"), memory=mem)
    r1 = room.run("Tôi tên Minh")
    assert r1.answer == "Chào Minh"
    r2 = room.run("Tôi tên gì?")
    assert r2.answer == "Tên bạn là Minh"
    second_turn_prompt = llm_a.seen[1][0][-1].content
    assert "Tôi tên Minh" in second_turn_prompt and "Chào Minh" in second_turn_prompt
    saved = mem.load()
    assert len(saved) == 4 and [m.role for m in saved] == ["user", "assistant", "user", "assistant"]


def test_invalid_peer_mode():
    try:
        normalize_peer_mode("debate")
        raise AssertionError("phải raise ValueError với peer_mode không hợp lệ")
    except ValueError:
        pass


def offline():
    test_agent_identity()
    test_verify_consensus_round2()
    test_critique_revise_consensus()
    test_agree_empty_fallback()
    test_round1_agree_ignored()
    test_max_rounds_cutoff_and_clamp()
    test_collab_mode_and_shared_tools()
    test_room_memory()
    test_invalid_peer_mode()
    print("\nP7 offline OK")


if __name__ == "__main__":
    offline()
