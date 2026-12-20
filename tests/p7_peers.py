"""Phase 7: Peer-to-peer multi-agent (PeerRoom).

  uv run python -m tests.p7_peers            # THẬT với LLM_PROVIDER (+ PEER_PROVIDER nếu có)
  uv run python -m tests.p7_peers --offline  # LLM giả có kịch bản
"""
import sys

from agent_demo import agent_trace
from agent_demo.agent import Agent
from agent_demo.llm.base import LLMClient, LLMResponse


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
    # Default caller remains "Agent"
    default_callers = []
    default_llm = ScriptedLLM([LLMResponse("hi")], callers=default_callers)
    default_agent = Agent(default_llm)
    assert default_agent.name == "Agent"
    assert default_agent.run("ping").answer == "hi"
    assert default_callers == ["Agent"]

    # Custom name + reset_trace=False preserves trace step numbering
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


def offline():
    test_agent_identity()
    print("\nP7 offline OK")


if __name__ == "__main__":
    offline()
