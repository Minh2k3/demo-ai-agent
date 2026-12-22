"""Shared domain types and value normalizers used across all modules."""
from dataclasses import dataclass, field

VALID_LANGS = ("vi", "en", "auto")
VALID_PEER_MODES = ("verify", "collab")
VALID_TOOL_POLICIES = ("strict", "descriptions_only", "neutral")


def normalize_lang(lang: str | None) -> str:
    val = (lang or "vi").strip().lower()
    if val not in VALID_LANGS:
        raise ValueError(f"Ngôn ngữ không hợp lệ: '{lang}'. Chọn một trong: {', '.join(VALID_LANGS)}")
    return val


def normalize_peer_mode(mode: str | None) -> str:
    val = (mode or "verify").strip().lower()
    if val not in VALID_PEER_MODES:
        raise ValueError(f"peer_mode không hợp lệ: '{mode}'. Chọn một trong: {', '.join(VALID_PEER_MODES)}")
    return val


def normalize_tool_policy(policy: str | None) -> str:
    val = (policy or "strict").strip().lower()
    if val not in VALID_TOOL_POLICIES:
        raise ValueError(f"tool_policy không hợp lệ: '{policy}'. Chọn một trong: {', '.join(VALID_TOOL_POLICIES)}")
    return val


@dataclass
class Message:
    """Format chuẩn nội bộ. content là str, hoặc list block:
      {"type":"text","text":...}
      {"type":"tool_use","id","name","input","meta"?}      (trong message assistant)
      {"type":"tool_result","tool_use_id","name","content"} (trong message user)
    Mỗi adapter dịch format này sang format riêng của provider."""
    role: str  # "user" | "assistant"  (system truyền riêng)
    content: str | list


def blocks(m: Message) -> list[dict]:
    return [{"type": "text", "text": m.content}] if isinstance(m.content, str) else m.content


@dataclass
class ToolSpec:
    """Mô tả tool gửi cho LLM (format chuẩn, adapter dịch sang từng provider)."""
    name: str
    description: str
    parameters: dict  # JSON schema
    tier: int = 1  # 1 = tool chuyên dụng (ưu tiên), 2 = công cụ tổng quát / fallback (vd run_bash)
    category: str = "general"


@dataclass
class ToolCall:
    """Ý định gọi tool mà LLM trả về (đã chuẩn hoá: arguments luôn là dict)."""
    id: str
    name: str
    arguments: dict
    meta: dict | None = None  # dữ liệu riêng provider cần gửi lại (vd Gemini thoughtSignature)


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = ""
    usage: dict = field(default_factory=dict)


@dataclass
class AgentResult:
    answer: str
    steps: int
    stop_reason: str  # final | max_steps | loop_detected | single_shot | empty_response
    messages: list = field(default_factory=list)


@dataclass
class PeerTurn:
    round: int
    speaker: str
    text: str
    agreed: bool
    steps: int
    stop_reason: str


@dataclass
class RoomResult:
    answer: str
    steps: int
    stop_reason: str  # consensus | max_rounds | single_shot
    turns: list[PeerTurn] = field(default_factory=list)
