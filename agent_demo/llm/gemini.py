import httpx

from ..core.types import ToolCall

from .base import LLMClient, LLMResponse, Message, blocks


class GeminiClient(LLMClient):
    name = "gemini"
    base = "https://generativelanguage.googleapis.com/v1beta/models"
    transport = None

    def _content(self, m: Message) -> dict:
        parts = []
        for b in blocks(m):
            if b["type"] == "text":
                parts.append({"text": b["text"]})
            elif b["type"] == "tool_use":
                p = {"functionCall": {"name": b["name"], "args": b["input"]}}
                if b.get("meta", {}) and b["meta"].get("thoughtSignature"):
                    p["thoughtSignature"] = b["meta"]["thoughtSignature"]  # Gemini 3 yêu cầu gửi lại
                parts.append(p)
            elif b["type"] == "tool_result":  # Gemini: functionResponse theo TÊN tool, không theo id
                parts.append({"functionResponse": {"name": b["name"], "response": {"result": b["content"]}}})
        return {"role": "model" if m.role == "assistant" else "user", "parts": parts}

    def _call(self, messages: list[Message], system: str | None, tools=None) -> LLMResponse:
        payload = {
            # Gemini gọi assistant là "model", nội dung nằm trong parts[]
            "contents": [self._content(m) for m in messages]
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            payload["tools"] = [{"functionDeclarations": [
                {"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools]}]
        url = f"{self.base}/{self.model}:generateContent"
        with httpx.Client(timeout=self.timeout, transport=self.transport) as c:
            r = c.post(url, json=payload, headers={"x-goog-api-key": self.api_key or ""})
        if r.status_code >= 400:
            raise RuntimeError(f"Gemini {r.status_code}: {r.text}")
        d = r.json()
        cand = d["candidates"][0]
        parts = cand.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts)
        # Gemini không trả id cho tool call -> tự sinh
        calls = [ToolCall(f"call_{i}", p["functionCall"]["name"], p["functionCall"].get("args", {}),
                          {"thoughtSignature": p["thoughtSignature"]} if "thoughtSignature" in p else None)
                 for i, p in enumerate(x for x in parts if "functionCall" in x)]
        u = d.get("usageMetadata", {})
        return LLMResponse(text, calls, cand.get("finishReason", ""),
                           {"in": u.get("promptTokenCount"), "out": u.get("candidatesTokenCount")})
