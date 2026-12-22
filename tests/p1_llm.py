"""Phase 1: LLM stateless.

  python -m tests.p1_llm            # chạy THẬT với LLM_PROVIDER (anthropic|gemini|ollama|groq|openrouter)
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

    # Groq & OpenRouter via make_client (OpenAICompatClient)
    import os
    old_env = {k: os.environ.get(k) for k in (
        "GROQ_API_KEY", "GROQ_MODEL", "OPENROUTER_API_KEY", "OPENROUTER_MODEL",
        "OPENROUTER_SITE_URL", "OPENROUTER_APP_NAME",
    )}
    try:
        os.environ["GROQ_API_KEY"] = "gsk_test"
        os.environ["GROQ_MODEL"] = "llama-3.3-70b-versatile"
        os.environ["OPENROUTER_API_KEY"] = "sk_or_test"
        os.environ["OPENROUTER_MODEL"] = "openai/gpt-4o-mini"
        os.environ["OPENROUTER_SITE_URL"] = "https://example.local"
        os.environ["OPENROUTER_APP_NAME"] = "demo-ai-agent"

        groq = make_client("groq")
        assert isinstance(groq, OpenAICompatClient) and groq.name == "groq"
        assert groq.base_url == "https://api.groq.com/openai/v1"
        assert groq.model == "llama-3.3-70b-versatile"

        or_client = make_client("openrouter:meta-llama/llama-3.3-70b-instruct:free")
        assert isinstance(or_client, OpenAICompatClient) and or_client.name == "openrouter"
        assert or_client.base_url == "https://openrouter.ai/api/v1"
        assert or_client.model == "meta-llama/llama-3.3-70b-instruct:free"

        seen_headers = {}
        def header_handler(tag):
            def h(req: httpx.Request):
                seen_headers[tag] = dict(req.headers)
                return httpx.Response(200, json={
                    "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                })
            return httpx.MockTransport(h)

        groq.transport = header_handler("groq")
        or_client.transport = header_handler("openrouter")
        assert groq.chat(msgs, system="SYS", caller="Test").text == "ok"
        assert or_client.chat(msgs, system="SYS", caller="Test").text == "ok"
        assert seen_headers["groq"]["authorization"] == "Bearer gsk_test"
        assert seen_headers["openrouter"]["authorization"] == "Bearer sk_or_test"
        assert seen_headers["openrouter"]["http-referer"] == "https://example.local"
        assert seen_headers["openrouter"]["x-title"] == "demo-ai-agent"
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    print("\nP1 offline OK")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
