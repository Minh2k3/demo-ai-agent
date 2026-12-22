import httpx

from ..core.types import ToolCall

from .base import LLMClient, LLMResponse, Message


class AnthropicClient(LLMClient):
    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"
    transport = None  # test có thể inject httpx.MockTransport

    def _msg(self, m: Message) -> dict:
        if isinstance(m.content, str):
            return {"role": m.role, "content": m.content}
        out = []  # Anthropic gần như dùng thẳng format chuẩn; chỉ bỏ field thừa
        for b in m.content:
            if b["type"] == "tool_use":
                out.append({"type": "tool_use", "id": b["id"], "name": b["name"], "input": b["input"]})
            elif b["type"] == "tool_result":
                out.append({"type": "tool_result", "tool_use_id": b["tool_use_id"], "content": b["content"]})
            else:
                out.append(b)
        return {"role": m.role, "content": out}

    def _call(self, messages: list[Message], system: str | None, tools=None) -> LLMResponse:
        payload = {
            "model": self.model,
            "max_tokens": 1024,  # BẮT BUỘC với Anthropic
            "messages": [self._msg(m) for m in messages],
        }
        if system:
            payload["system"] = system  # system là field riêng, không nằm trong messages
        if tools:
            payload["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters}
                                for t in tools]
        headers = {"x-api-key": self.api_key or "", "anthropic-version": "2023-06-01"}
        with httpx.Client(timeout=self.timeout, transport=self.transport) as c:
            r = c.post(self.url, json=payload, headers=headers)
        if r.status_code >= 400:
            raise RuntimeError(f"Anthropic {r.status_code}: {r.text}")
        d = r.json()
        text = "".join(b.get("text", "") for b in d["content"] if b["type"] == "text")
        calls = [ToolCall(b["id"], b["name"], b["input"]) for b in d["content"] if b["type"] == "tool_use"]
        u = d.get("usage", {})
        return LLMResponse(text, calls, d.get("stop_reason", ""),
                           {"in": u.get("input_tokens"), "out": u.get("output_tokens")})
