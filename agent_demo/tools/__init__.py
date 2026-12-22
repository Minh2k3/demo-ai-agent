"""Tools package: ToolRegistry, ACI policy, and build_registry() over modular tool packs."""
from ..core.types import VALID_TOOL_POLICIES, ToolCall, ToolSpec, normalize_tool_policy
from .packs import (
    BUILTIN,
    calculator,
    get_current_time,
    register_bash_tool,
    register_file_tools,
    register_memory_tools,
    register_todo_tools,
)
from .policy import build_policy_prompt
from .registry import ToolRegistry


def build_registry(
    names: list[str],
    world=None,
    long_memory=None,
    file_world=None,
    bash_runner=None,
    tool_policy: str = "strict",
) -> ToolRegistry | None:
    """names rỗng/'none' -> None (thành phần Tools TẮT, không gửi tools= cho LLM)."""
    names = [n for n in names if n and n != "none"]
    if not names:
        return None
    policy = normalize_tool_policy(tool_policy)
    contrastive = policy != "neutral"
    reg = ToolRegistry()
    for n in names:
        if n in BUILTIN:
            reg.register(BUILTIN[n], tier=1, category=n)
        elif n == "todo":
            if world is None:
                raise ValueError("Tool group 'todo' cần TodoWorld")
            register_todo_tools(reg, world)
        elif n == "memory":
            if long_memory is None:
                raise ValueError("Tool group 'memory' cần LongMemory (--memory-long=on)")
            register_memory_tools(reg, long_memory)
        elif n == "files":
            if file_world is None:
                raise ValueError("Tool group 'files' cần FileWorld")
            register_file_tools(reg, file_world, contrastive=contrastive)
        elif n == "bash":
            runner = bash_runner if bash_runner is not None else (file_world.bash if file_world is not None else None)
            if runner is None:
                raise ValueError("Tool group 'bash' cần BashRunner hoặc FileWorld")
            register_bash_tool(reg, runner, contrastive=contrastive)
        else:
            raise ValueError(
                f"Unknown tool group '{n}'. Có: {list(BUILTIN) + ['todo', 'memory', 'files', 'bash']}"
            )
    return reg


__all__ = [
    "BUILTIN",
    "ToolCall",
    "ToolRegistry",
    "ToolSpec",
    "VALID_TOOL_POLICIES",
    "build_policy_prompt",
    "build_registry",
    "calculator",
    "get_current_time",
    "normalize_tool_policy",
]
