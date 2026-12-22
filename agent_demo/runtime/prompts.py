"""Centralized prompt templates, language normalization, and turn reminders."""
from datetime import date

from ..core.types import VALID_LANGS, Message, normalize_lang

_WEEKDAYS_VI = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
_WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

SYSTEM_PROMPTS = {
    "vi": ("Bạn là trợ lý hữu ích. Khi cần thông tin, tính toán hoặc thao tác TODO, hãy dùng tool được cung cấp "
           "thay vì đoán hay bịa ID. Mặc định trả lời bằng tiếng Việt, trừ khi người dùng yêu cầu rõ ràng bằng "
           "ngôn ngữ khác."),
    "en": ("You are a helpful assistant. When you need information, calculations, or TODO operations, use the provided "
           "tools instead of guessing or making up IDs. Reply in English by default (even if tool outputs or "
           "descriptions are in another language), unless the user explicitly asks for another language."),
    "auto": ("You are a helpful assistant. When you need information, calculations, or TODO operations, use the "
             "provided tools instead of guessing or making up IDs. Always reply in the exact same language as the "
             "user's latest message, regardless of the language of tool outputs or descriptions."),
}
SYSTEM = SYSTEM_PROMPTS["vi"]

MEMORY_HINTS = {
    "vi": "\nKhi người dùng nói điều gì cần nhớ lâu dài (sở thích, thói quen), hãy gọi tool remember.",
    "en": "\nWhen the user shares something worth remembering long-term (preferences, habits), call the remember tool.",
    "auto": "\nWhen the user shares something worth remembering long-term (preferences, habits), call the remember tool.",
}

_TURN_LANG_REMINDERS = {
    "en": "\n[Language rule: reply in English unless the user explicitly asked for another language.]",
    "vi": "\n[Quy tắc ngôn ngữ: trả lời bằng tiếng Việt trừ khi người dùng yêu cầu rõ ràng ngôn ngữ khác.]",
}


def with_lang_reminder(messages: list[Message], lang: str) -> list[Message]:
    """Gắn nhắc ngôn ngữ vào lượt user hiện tại khi gửi LLM (không sửa lịch sử lưu trong memory)."""
    reminder = _TURN_LANG_REMINDERS.get(lang)
    if not reminder:
        return messages
    out = list(messages)
    for i in range(len(out) - 1, -1, -1):
        if out[i].role == "user" and isinstance(out[i].content, str):
            out[i] = Message("user", out[i].content + reminder)
            break
    return out


def default_system(lang: str = "vi") -> str:
    lang = normalize_lang(lang)
    today = date.today()
    if lang == "vi":
        return f"{SYSTEM_PROMPTS['vi']}\nHôm nay là {_WEEKDAYS_VI[today.weekday()]}, ngày {today.isoformat()}."
    return f"{SYSTEM_PROMPTS[lang]}\nToday is {_WEEKDAYS_EN[today.weekday()]}, {today.isoformat()}."


__all__ = [
    "MEMORY_HINTS",
    "SYSTEM",
    "SYSTEM_PROMPTS",
    "VALID_LANGS",
    "default_system",
    "normalize_lang",
    "with_lang_reminder",
]
