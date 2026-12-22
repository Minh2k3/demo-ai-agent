"""Core domain contracts and configuration (Layer 0 — zero upward dependencies)."""
from .config import DEFAULT_CONFIG_FILE, AgentConfig, parse_args
from .types import (
    VALID_LANGS,
    VALID_PEER_MODES,
    VALID_TOOL_POLICIES,
    AgentResult,
    LLMResponse,
    Message,
    PeerTurn,
    RoomResult,
    ToolCall,
    ToolSpec,
    blocks,
    normalize_lang,
    normalize_peer_mode,
    normalize_tool_policy,
)

__all__ = [
    "AgentConfig",
    "AgentResult",
    "DEFAULT_CONFIG_FILE",
    "LLMResponse",
    "Message",
    "PeerTurn",
    "RoomResult",
    "ToolCall",
    "ToolSpec",
    "VALID_LANGS",
    "VALID_PEER_MODES",
    "VALID_TOOL_POLICIES",
    "blocks",
    "normalize_lang",
    "normalize_peer_mode",
    "normalize_tool_policy",
    "parse_args",
]
