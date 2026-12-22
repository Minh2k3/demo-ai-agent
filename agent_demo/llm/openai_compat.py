"""Dùng cho Ollama / LM Studio / bất kỳ server OpenAI-compatible."""
import json

import httpx

from ..core.types import ToolCall

from .base import LLMClient, LLMResponse, Message


class OpenAICompatClient(LLMClient):
    name = "openai_compat"
    transport = None

    def __init__(self, model, api_key=None, base_url="http://localhost:11434/v1", timeout=300):
        super().__init__(model, api_key, timeout)
        self.base_url = base_url.rstrip("/")

    def _msgs(self, messages: list[Message]) -> list[dict]:
        """OpenAI: tool_calls nằm cạnh assistant message; mỗi kết quả là 1 message role='tool' riêng."""
        out = []
        for m in messages:
            if isinstance(m.content, str):
                out.append({"role": m.role, "content": m.content})
                continue
            text = "".join(b["text"] for b in m.content if b["type"] == "text")
            uses = [b for b in m.content if b["type"] == "tool_use"]
            if uses:
                out.append({"role": "assistant", "content": text or None, "tool_calls": [
                    {"id": b["id"], "type": "function",
                     "function": {"name": b["name"], "arguments": json.dumps(b["input"], ensure_ascii=False)}}
                    for b in uses]})
            elif text:
                out.append({"role": m.role, "content": text})
            for b in m.content:
                if b["type"] == "tool_result":
                    out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]})
        return out

    def _call(self, messages: list[Message], system: str | None, tools=None) -> LLMResponse:
        msgs = ([{"role": "system", "content": system}] if system else []) + self._msgs(messages)  # system nằm TRONG messages
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {"model": self.model, "messages": msgs}
        if tools:
            body["tools"] = [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.parameters}} for t in tools]
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as c:
                r = c.post(f"{self.base_url}/chat/completions",
                           json=body, headers=headers)
        except httpx.ConnectError as e:
            raise RuntimeError(f"Không kết nối được {self.base_url} - Ollama đã chạy chưa? ({e})")
        if r.status_code >= 400:
            raise RuntimeError(f"OpenAI-compat {r.status_code}: {r.text} (model đã `ollama pull {self.model}` chưa?)")
        d = r.json()
        ch = d["choices"][0]
        u = d.get("usage", {})
        # OpenAI/Ollama: arguments là STRING JSON -> chuẩn hoá về dict
        calls = []
        for i, tc in enumerate(ch["message"].get("tool_calls") or []):
            args = tc["function"].get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"_raw": args}  # model nhỏ trả JSON hỏng -> để tool báo lỗi
            calls.append(ToolCall(tc.get("id") or f"call_{i}", tc["function"]["name"], args))
        return LLMResponse(ch["message"].get("content") or "", calls, ch.get("finish_reason", ""),
                           {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens")})
