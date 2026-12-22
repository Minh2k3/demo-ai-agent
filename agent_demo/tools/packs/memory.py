"""Tool pack for LongMemory (remember / recall)."""
from ...memory.long_term import LongMemory


def register_memory_tools(registry, mem: LongMemory) -> None:
    def remember(fact: str, key: str = "") -> str:
        """Save a long-term fact or user preference to remember across future sessions (e.g., preferred reminder time).
        Only store durable information, not temporary details.

        Args:
            fact: concise description, e.g. 'User prefers reminders at 8am'
            key: short label used to overwrite when info changes, e.g. 'reminder_time' (optional)
        """
        return mem.remember(fact, key)

    def recall(query: str = "") -> str:
        """Search long-term memories saved about the user.

        Args:
            query: keyword to search for (leave empty to list all)
        """
        return mem.recall(query)

    registry.register(remember, tier=1, category="memory")
    registry.register(recall, tier=1, category="memory")
