"""Phase 3: Agent loop.

  python -m tests.p3_loop            # THẬT với LLM_PROVIDER
  python -m tests.p3_loop --offline  # LLM giả có kịch bản + kiểm dịch history cho 3 provider
"""
import json
import sys

import httpx

from agent_demo.runtime.agent import Agent
from agent_demo.llm.base import LLMClient, LLMResponse, Message, make_client
from agent_demo.tools import ToolCall, build_registry

Q = "Lấy giờ hiện tại rồi lấy số giờ nhân với 7. Dùng tool."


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


def offline():
    reg = build_registry(["calc", "time"])
    tc = lambda i, n, a: LLMResponse("", [ToolCall(i, n, a)])
    # 1) chuỗi 3 bước: time -> calc -> final
    llm = ScriptedLLM([tc("1", "get_current_time", {}), tc("2", "calculator", {"expression": "12*7"}),
                       LLMResponse("Kết quả 84")])
    r = Agent(llm, reg).run("q")
    assert (r.stop_reason, r.steps, r.answer) == ("final", 3, "Kết quả 84"), r
    # history gửi ở lượt 3 phải có đủ: user, assistant(tool_use), user(tool_result) x2
    assert [m.role for m in llm.seen[2]] == ["user", "assistant", "user", "assistant", "user"]
    # 2) max_steps
    r = Agent(ScriptedLLM([tc("1", "get_current_time", {})]), reg, max_steps=1).run("q")
    assert r.stop_reason == "max_steps", r
    # 3) phát hiện lặp (cùng call, cùng kết quả 3 lần)
    r = Agent(ScriptedLLM([tc("1", "calculator", {"expression": "1+1"})]), reg, max_steps=10).run("q")
    assert r.stop_reason == "loop_detected" and r.steps == 3, r
    # 4) tool lỗi không crash; LLM nhận được ERROR
    llm = ScriptedLLM([tc("1", "nope", {}), LLMResponse("ok")])
    r = Agent(llm, reg).run("q")
    assert "ERROR" in llm.seen[1][-1].content[0]["content"] and r.stop_reason == "final"
    # 5) loop OFF: chỉ 1 lần gọi LLM, không chạy tool
    llm = ScriptedLLM([tc("1", "get_current_time", {})])
    r = Agent(llm, reg, loop=False).run("q")
    assert r.stop_reason == "single_shot" and llm.i == 1
    # 6) tools OFF: không gửi tools
    r = Agent(ScriptedLLM([LLMResponse("hi")]), None).run("q")
    assert r.stop_reason == "final"

    # 7) dịch history cho từng provider
    from agent_demo.llm.anthropic import AnthropicClient
    from agent_demo.llm.gemini import GeminiClient
    from agent_demo.llm.openai_compat import OpenAICompatClient
    hist = [Message("user", "q"),
            Message("assistant", [{"type": "tool_use", "id": "t1", "name": "calculator",
                                   "input": {"expression": "1+1"}, "meta": {"thoughtSignature": "SIG"}}]),
            Message("user", [{"type": "tool_result", "tool_use_id": "t1", "name": "calculator", "content": "2"}])]
    seen = {}

    def mock(name, body):
        return httpx.MockTransport(lambda req: (seen.__setitem__(name, json.loads(req.content)),
                                                httpx.Response(200, json=body))[1])
    a = AnthropicClient("m", "k"); a.transport = mock("a", {"content": [{"type": "text", "text": "2"}]})
    g = GeminiClient("m", "k"); g.transport = mock("g", {"candidates": [{"content": {"parts": [{"text": "2"}]}}]})
    o = OpenAICompatClient("m"); o.transport = mock("o", {"choices": [{"message": {"content": "2"}}]})
    for c in (a, g, o):
        c.chat(hist, tools=reg.specs(), caller="Test")
    assert seen["a"]["messages"][1]["content"][0]["type"] == "tool_use"
    assert seen["a"]["messages"][2]["content"][0]["tool_use_id"] == "t1"
    gp = seen["g"]["contents"]
    assert gp[1]["role"] == "model" and gp[1]["parts"][0]["thoughtSignature"] == "SIG"
    assert gp[2]["parts"][0]["functionResponse"]["name"] == "calculator"
    om = seen["o"]["messages"]
    assert om[1]["tool_calls"][0]["function"]["arguments"] == '{"expression": "1+1"}'
    assert om[2] == {"role": "tool", "tool_call_id": "t1", "content": "2"}
    print("\nP3 offline OK")


def real():
    reg = build_registry(["calc", "time"])
    llm = make_client()
    print("\n=== Loop ON ===")
    r = Agent(llm, reg, loop=True, max_steps=8).run(Q)
    print(f"-> {r.steps} bước, {r.stop_reason}: {r.answer}")
    assert r.stop_reason == "final" and r.steps >= 2, "kỳ vọng ≥2 bước (time -> calc -> final)"
    print("\n=== Loop OFF (cùng câu hỏi) ===")
    r = Agent(llm, reg, loop=False).run(Q)
    print(f"-> {r.steps} bước, {r.stop_reason}: {r.answer}")
    assert r.stop_reason == "single_shot"
    print("\n=== max_steps=1 ===")
    r = Agent(llm, reg, max_steps=1).run(Q)
    print(f"-> {r.stop_reason}: {r.answer}")
    assert r.stop_reason == "max_steps"
    print("\nP3 OK")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
