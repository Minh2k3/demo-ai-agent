"""Phase 7: Peer-to-peer multi-agent (PeerRoom).

  uv run python -m tests.p7_peers            # THẬT với LLM_PROVIDER (+ PEER_PROVIDER nếu có)
  uv run python -m tests.p7_peers --offline  # LLM giả có kịch bản
"""
import os
import sys

from agent_demo.cli.repl import handle_command
from agent_demo.core.config import parse_args
from agent_demo.llm.base import LLMClient, LLMResponse, make_client
from agent_demo.memory import ConversationMemory
from agent_demo.observability import trace as agent_trace
from agent_demo.runtime import Agent, AgentSession, PeerRoom, normalize_peer_mode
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
    prev_trace = os.environ.get("TRACE")
    os.environ["TRACE"] = "1"
    try:
        agent_trace.reset_step()
        r1 = a.run("q1", reset_trace=False)
        step_after_first = agent_trace._step
        r2 = a.run("q2", reset_trace=False)
        assert r1.answer == "hello" and r2.answer == "world"
        assert callers == ["AgentA", "AgentA"]
        assert agent_trace._step > step_after_first
    finally:
        if prev_trace is None:
            os.environ.pop("TRACE", None)
        else:
            os.environ["TRACE"] = prev_trace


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


def test_config_and_build_agent():
    c_ollama = make_client("ollama:qwen2.5:14b")
    assert c_ollama.name == "openai_compat" and c_ollama.model == "qwen2.5:14b", (c_ollama.name, c_ollama.model)
    c_gemini = make_client("gemini:gemini-2.5-pro")
    assert c_gemini.name == "gemini" and c_gemini.model == "gemini-2.5-pro", (c_gemini.name, c_gemini.model)

    cfg_off, _ = parse_args(["--peers=off", "--tools=calc", "--world=off", "--memory-long=off", "--provider=ollama"])
    assert cfg_off.peers is False
    assert "Peers=OFF" in cfg_off.describe(c_ollama)
    with AgentSession(cfg_off) as sess_off:
        assert isinstance(sess_off.runner, Agent), type(sess_off.runner)

    cfg_same, _ = parse_args([
        "--peers=on", "--peer-mode=verify", "--max-rounds=4",
        "--tools=calc", "--world=off", "--memory-long=off", "--provider=ollama",
    ])
    with AgentSession(cfg_same) as sess_same:
        runner_same = sess_same.runner
        assert isinstance(runner_same, PeerRoom), type(runner_same)
        assert runner_same.agent_a.tools is runner_same.agent_b.tools
        assert runner_same.agent_a.llm is runner_same.agent_b.llm
        assert runner_same.agent_a.memory is None and runner_same.agent_b.memory is None

    cfg_diff, _ = parse_args([
        "--peers=on", "--peer-mode=collab", "--max-rounds=6",
        "--tools=calc", "--world=off", "--memory-long=off",
        "--provider=ollama:qwen2.5:7b", "--peer-provider=gemini:gemini-2.5-flash",
    ])
    assert cfg_diff.peers is True and cfg_diff.peer_mode == "collab" and cfg_diff.max_rounds == 6
    assert cfg_diff.peer_provider == "gemini:gemini-2.5-flash"
    with AgentSession(cfg_diff) as sess_diff:
        runner_diff = sess_diff.runner
        assert isinstance(runner_diff, PeerRoom)
        assert runner_diff.agent_a.llm.name == "openai_compat" and runner_diff.agent_a.llm.model == "qwen2.5:7b"
        assert runner_diff.agent_b.llm.name == "gemini" and runner_diff.agent_b.llm.model == "gemini-2.5-flash"
        assert runner_diff.agent_a.llm is not runner_diff.agent_b.llm
        desc = sess_diff.describe()
        assert "Peers=on(mode=collab,max_rounds=6)" in desc, desc
        assert "A:openai_compat:qwen2.5:7b" in desc and "B:gemini:gemini-2.5-flash" in desc, desc


def test_agree_preserves_negative_and_bullets():
    for reply, expected in [
        ("[AGREE]\n-5", "-5"),
        ("[AGREE] -5", "-5"),
        ("[AGREE]\n- Item 1\n- Item 2", "- Item 1\n- Item 2"),
        ("[AGREE] - 42", "42"),
    ]:
        llm_a = ScriptedLLM([LLMResponse(expected)])
        llm_b = ScriptedLLM([LLMResponse(reply)])
        room = PeerRoom(Agent(llm_a, name="AgentA"), Agent(llm_b, name="AgentB"))
        res = room.run("q")
        assert res.stop_reason == "consensus" and res.answer == expected, (reply, res.answer)


def test_lang_auto_prompt_preserves_user_language():
    llm_a = ScriptedLLM([LLMResponse("42")])
    llm_b = ScriptedLLM([LLMResponse("[AGREE] 42")])
    room = PeerRoom(Agent(llm_a, lang="auto", name="AgentA"), Agent(llm_b, lang="auto", name="AgentB"), lang="auto")
    res = room.run("6 nhân 7 bằng mấy?")
    assert res.stop_reason == "consensus"
    prompt_a = llm_a.seen[0][0][-1].content
    prompt_b = llm_b.seen[0][0][-1].content
    assert "same language as the user's question" in prompt_a.lower(), prompt_a
    assert "same language as the user's question" in prompt_b.lower(), prompt_b


def test_repl_peers_and_cli_edge_cases():
    cfg_clamp, _ = parse_args([
        "--peers=on", "--max-rounds=1", "--tools=calc", "--world=off", "--memory-long=off", "--provider=ollama",
    ])
    assert cfg_clamp.max_rounds == 2

    cfg, _ = parse_args(["--peers=off", "--tools=calc", "--world=off", "--memory-long=off", "--provider=ollama"])
    with AgentSession(cfg) as session:
        runner = session.runner
        assert isinstance(runner, Agent)

        handled = handle_command("/peers invalid", session)
        assert handled and session.runner is runner

        handled = handle_command("/peers verify", session)
        assert handled and isinstance(session.runner, PeerRoom) and session.runner.mode == "verify"

        handled = handle_command("/peers collab", session)
        assert handled and isinstance(session.runner, PeerRoom) and session.runner.mode == "collab"

        handled = handle_command("/peers off", session)
        assert handled and isinstance(session.runner, Agent)

    # single_shot early stop inside PeerRoom
    reg = build_registry(["calc"])
    llm_a = ScriptedLLM([LLMResponse("", [ToolCall("1", "calculator", {"expression": "2+2"})])])
    llm_b = ScriptedLLM([LLMResponse("[AGREE] 4")])
    room = PeerRoom(Agent(llm_a, tools=reg, loop=False, name="AgentA"),
                    Agent(llm_b, tools=reg, loop=False, name="AgentB"))
    res = room.run("2+2?")
    assert res.stop_reason == "single_shot" and len(res.turns) == 1, res


def test_empty_response_no_false_consensus():
    # Scenario 1: AgentB bị MALFORMED_RESPONSE ở lượt 2, AgentA cố [AGREE] ở lượt 3 (không được tính),
    # lượt 4 AgentB phục hồi và đồng thuận thật.
    llm_a = ScriptedLLM([LLMResponse("216 hours"), LLMResponse("[AGREE] 216 hours")])
    llm_b = ScriptedLLM([
        LLMResponse("", stop_reason="MALFORMED_RESPONSE"),
        LLMResponse("[AGREE] 216.82 hours"),
    ])
    room = PeerRoom(
        Agent(llm_a, lang="en", name="AgentA"),
        Agent(llm_b, lang="en", name="AgentB"),
        mode="collab",
        max_rounds=4,
        lang="en",
    )
    res = room.run("How many hours left?")
    assert res.stop_reason == "consensus", res
    assert len(res.turns) == 4, res.turns
    assert res.turns[1].stop_reason == "empty_response" and not res.turns[1].agreed
    assert "MALFORMED_RESPONSE" in res.turns[1].text and "216 hours" not in res.turns[1].text
    assert res.turns[2].agreed is False
    assert res.turns[3].agreed is True and res.answer == "216.82 hours"

    # Scenario 2: AgentB liên tục lỗi tới max_rounds -> dừng max_rounds, lấy câu trả lời hợp lệ cuối của AgentA.
    llm_a2 = ScriptedLLM([LLMResponse("216 hours"), LLMResponse("[AGREE] 216 hours")])
    llm_b2 = ScriptedLLM([
        LLMResponse("", stop_reason="MALFORMED_RESPONSE"),
        LLMResponse("", stop_reason="MALFORMED_RESPONSE"),
    ])
    room2 = PeerRoom(
        Agent(llm_a2, lang="en", name="AgentA"),
        Agent(llm_b2, lang="en", name="AgentB"),
        mode="collab",
        max_rounds=4,
        lang="en",
    )
    res2 = room2.run("How many hours left?")
    assert res2.stop_reason == "max_rounds", res2
    assert res2.answer == "216 hours", res2.answer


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
    test_config_and_build_agent()
    test_agree_preserves_negative_and_bullets()
    test_lang_auto_prompt_preserves_user_language()
    test_repl_peers_and_cli_edge_cases()
    test_empty_response_no_false_consensus()
    print("\nP7 offline OK")


def real():
    import os

    llm_a = make_client()
    peer_prov = os.getenv("PEER_PROVIDER")
    llm_b = make_client(peer_prov) if peer_prov else llm_a
    reg = build_registry(["calc", "time"])
    room = PeerRoom(
        Agent(llm_a, tools=reg, name="AgentA"),
        Agent(llm_b, tools=reg, name="AgentB"),
        mode="verify",
        max_rounds=4,
        on_turn=lambda t: print(f"\n[{t.speaker} - lượt {t.round}{' - AGREE' if t.agreed else ''}]: {t.text}"),
    )
    res = room.run("Tính (17 * 23) + 5 bằng tool calculator rồi kiểm chứng lại kết quả.")
    print(f"\n-> Consensus ({len(res.turns)} lượt, {res.steps} bước, {res.stop_reason}): {res.answer}")
    assert len(res.turns) >= 2 and "396" in res.answer, res
    print("\nP7 OK")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
