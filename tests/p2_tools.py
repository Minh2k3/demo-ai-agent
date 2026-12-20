"""Phase 2: Tools / function calling.

  python -m tests.p2_tools            # THẬT: LLM đề xuất tool_call, ta tự dispatch bằng tay rồi DỪNG
  python -m tests.p2_tools --offline  # mock HTTP: kiểm parse tool_call của 3 provider + registry
"""
import sys

import httpx

from agent_demo.llm.base import Message, make_client
from agent_demo.tools import ToolCall, build_registry


def check_registry():
    reg = build_registry(["calc", "time"])
    spec = {s.name: s for s in reg.specs()}
    assert spec["calculator"].parameters["required"] == ["expression"]
    assert spec["calculator"].parameters["properties"]["expression"]["type"] == "string"
    assert reg.dispatch(ToolCall("1", "calculator", {"expression": "(17*23)+5"}), "Test") == "396"
    assert reg.dispatch(ToolCall("1", "calculator", {"expression": "__import__('os')"}), "Test").startswith("ERROR")
    assert reg.dispatch(ToolCall("1", "nope", {}), "Test").startswith("ERROR")
    assert build_registry(["none"]) is None  # Tools TẮT
    print("registry OK")


def real():
    check_registry()
    llm = make_client()
    reg = build_registry(["calc", "time"])
    print("\n=== Tools BẬT ===")
    for q in ("Bây giờ mấy giờ?", "Tính giúp tôi (17*23)+5"):
        resp = llm.chat([Message("user", q)], tools=reg.specs(), caller="Test")
        assert resp.tool_calls, f"LLM không trả tool_call cho: {q!r} (text={resp.text!r})"
        for c in resp.tool_calls:
            print(f"-> LLM ĐỀ XUẤT {c.name}({c.arguments}); ta tự chạy:", reg.dispatch(c, "Test"))
        # DỪNG ở đây: chưa gửi kết quả lại cho LLM (việc của Agent loop - Phase 3)
    print("\n=== Tools TẮT (tools=None) ===")
    resp = llm.chat([Message("user", "Bây giờ mấy giờ?")], tools=None, caller="Test")
    assert not resp.tool_calls
    print("Không có tool_call, chỉ text:", resp.text[:100])
    print("\nP2 OK")


def offline():
    import json
    from agent_demo.llm.anthropic import AnthropicClient
    from agent_demo.llm.gemini import GeminiClient
    from agent_demo.llm.openai_compat import OpenAICompatClient

    check_registry()
    reg = build_registry(["calc"])
    seen = {}

    def mock(name, body):
        def h(req):
            seen[name] = json.loads(req.content)
            return httpx.Response(200, json=body)
        return httpx.MockTransport(h)

    a = AnthropicClient("m", "k"); a.transport = mock("a", {"content": [
        {"type": "tool_use", "id": "tu1", "name": "calculator", "input": {"expression": "1+1"}}], "stop_reason": "tool_use"})
    g = GeminiClient("m", "k"); g.transport = mock("g", {"candidates": [{"content": {"parts": [
        {"functionCall": {"name": "calculator", "args": {"expression": "1+1"}}}]}, "finishReason": "STOP"}]})
    o = OpenAICompatClient("m"); o.transport = mock("o", {"choices": [{"message": {"content": None, "tool_calls": [
        {"id": "c1", "function": {"name": "calculator", "arguments": "{\"expression\": \"1+1\"}"}}]},
        "finish_reason": "tool_calls"}]})
    for c in (a, g, o):
        r = c.chat([Message("user", "x")], tools=reg.specs(), caller="Test")
        assert (r.tool_calls[0].name, r.tool_calls[0].arguments) == ("calculator", {"expression": "1+1"}), r
    assert seen["a"]["tools"][0]["input_schema"]["required"] == ["expression"]
    assert seen["g"]["tools"][0]["functionDeclarations"][0]["name"] == "calculator"
    assert seen["o"]["tools"][0]["function"]["parameters"]["type"] == "object"
    print("\nP2 offline OK")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
