"""Phase 1 - LLM: giao diện chuẩn hoá. LLM là hàm STATELESS: messages -> LLMResponse."""
import os
import time
from abc import ABC, abstractmethod

from ..core.types import LLMResponse, Message, blocks
from ..observability import trace


class LLMClient(ABC):
    name = "base"

    def __init__(self, model: str, api_key: str | None = None, timeout: float = 120):
        self.model, self.api_key, self.timeout = model, api_key, timeout

    @abstractmethod
    def _call(self, messages: list[Message], system: str | None, tools: list | None) -> LLMResponse:
        """Mỗi provider tự dịch Message/ToolSpec chuẩn -> payload riêng, rồi dịch response về LLMResponse."""

    def chat(self, messages: list[Message], system: str | None = None, tools: list | None = None,
             caller: str = "Caller") -> LLMResponse:
        t0 = time.perf_counter()
        resp = self._call(messages, system, tools)
        trace.log(
            caller, f"LLM[{self.name}:{self.model}]",
            {"system": system, "messages": [(m.role, m.content) for m in messages],
             "tools": [t.name for t in tools] if tools else "OFF"},
            {"text": resp.text, "tool_calls": [(c.name, c.arguments) for c in resp.tool_calls],
             "stop": resp.stop_reason, "usage": resp.usage},
            (time.perf_counter() - t0) * 1000,
        )
        return resp


def make_client(provider: str | None = None) -> LLMClient:
    """Chọn provider qua env LLM_PROVIDER = anthropic | gemini | ollama | groq | openrouter (hỗ trợ 'provider:model')."""
    from dotenv import load_dotenv

    load_dotenv()
    raw = (provider or os.getenv("LLM_PROVIDER", "ollama")).strip()
    if ":" in raw:
        prov, model_override = raw.split(":", 1)
        prov = prov.strip().lower()
        model_override = model_override.strip() or None
    else:
        prov, model_override = raw.lower(), None

    if prov == "anthropic":
        from .anthropic import AnthropicClient
        return AnthropicClient(model_override or os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5"),
                               os.getenv("ANTHROPIC_API_KEY"))
    if prov == "gemini":
        from .gemini import GeminiClient
        return GeminiClient(model_override or os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                            os.getenv("GEMINI_API_KEY"))
    if prov == "ollama":
        from .openai_compat import OpenAICompatClient
        return OpenAICompatClient(model_override or os.getenv("OLLAMA_MODEL", "qwen2.5:7b"), None,
                                  base_url=os.getenv("OLLAMA_URL", "http://localhost:11434/v1"))
    if prov == "groq":
        from .openai_compat import OpenAICompatClient
        return OpenAICompatClient(
            model_override or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            os.getenv("GROQ_API_KEY"),
            base_url=os.getenv("GROQ_URL", "https://api.groq.com/openai/v1"),
            timeout=120,
            name="groq",
        )
    if prov == "openrouter":
        from .openai_compat import OpenAICompatClient
        extra_headers = {}
        if site := os.getenv("OPENROUTER_SITE_URL"):
            extra_headers["HTTP-Referer"] = site
        if title := os.getenv("OPENROUTER_APP_NAME"):
            extra_headers["X-Title"] = title
        return OpenAICompatClient(
            model_override or os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
            os.getenv("OPENROUTER_API_KEY"),
            base_url=os.getenv("OPENROUTER_URL", "https://openrouter.ai/api/v1"),
            timeout=120,
            name="openrouter",
            extra_headers=extra_headers or None,
        )
    raise ValueError(f"Unknown provider: {raw}")
