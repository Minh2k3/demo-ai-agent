"""Observability package: structured trace logging and ANSI terminal styling."""
from . import colors, trace


def configure(*, trace_enabled: bool | None = None, color_mode: str | None = None) -> None:
    """Explicitly configure tracing and ANSI colors without hidden env mutations in config parsing."""
    if trace_enabled is not None:
        trace.configure(trace_enabled)
    if color_mode is not None:
        colors.configure(color_mode)


__all__ = ["colors", "configure", "trace"]
