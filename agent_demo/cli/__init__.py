"""CLI package: thin terminal presentation and REPL command routing."""
from .repl import handle_command, run_repl

__all__ = ["handle_command", "run_repl"]
