"""Phase 1: LLM stateless.

  python -m tests.p1_llm            # chạy THẬT với LLM_PROVIDER (anthropic|gemini|ollama)
  python -m tests.p1_llm --offline  # kiểm tra adapter bằng mock HTTP (không cần key/mạng)
"""
import sys

import httpx

from agent_demo.llm.base import Message, make_client


def real():
    llm = make_client()
    q1 = Message("user", "Tên tôi là An. Hãy chào tôi ngắn gọn.")
    a1 = llm.chat([q1], caller="Test")
    q2 = Message("user", "Tên tôi là gì?")
    print("\n--- KHÔNG gửi lịch sử ---")
    no_hist = llm.chat([q2], caller="Test")
    print("\n--- CÓ gửi lịch sử ---")
    with_hist = llm.chat([q1, Message("assistant", a1.text), q2], caller="Test")
    print("\nKhông lịch sử:", no_hist.text[:100])
    print("Có lịch sử   :", with_hist.text[:100])
    assert "An" in with_hist.text, "Có lịch sử mà vẫn không nhớ?"


def offline():
    from agent_demo.llm.anthropic import AnthropicClient
    from agent_demo.llm.gemini import GeminiClient
    from agent_demo.llm.openai_compat import OpenAICompatClient

    seen = {}

    def handler(name, body):
        def h(req: httpx.Request):
            import json
            seen[name] = json.loads(req.content)
            return httpx.Response(200, json=body)
        return httpx.MockTransport(h)

    a = AnthropicClient("m", "k"); a.transport = handler("anthropic", {
        "content": [{"type": "text", "text": "hi"}], "stop_reason": "end_turn",
        "usage": {"input_tokens": 1, "output_tokens": 2}})
    g = GeminiClient("m", "k"); g.transport = handler("gemini", {
        "candidates": [{"content": {"parts": [{"text": "hi"}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 2}})
    o = OpenAICompatClient("m"); o.transport = handler("openai", {
        "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 2}})

    msgs = [Message("user", "a"), Message("assistant", "b"), Message("user", "c")]
    for c in (a, g, o):
        assert c.chat(msgs, system="SYS", caller="Test").text == "hi"
    assert seen["anthropic"]["system"] == "SYS" and seen["anthropic"]["max_tokens"]
    assert seen["gemini"]["contents"][1]["role"] == "model"
    assert "systemInstruction" in seen["gemini"]
    assert seen["openai"]["messages"][0] == {"role": "system", "content": "SYS"}
    print("\nP1 offline OK")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
