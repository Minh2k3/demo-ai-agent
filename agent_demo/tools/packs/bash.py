"""Tool pack for BashRunner (Tier 2 general CLI tool with contrastive/neutral ACI descriptions)."""
from ...world.bash import BashRunner


def register_bash_tool(registry, runner: BashRunner, contrastive: bool = True) -> None:
    """Đăng ký tool run_bash (Tier 2 — fallback) chạy trong thư mục sandbox."""

    def run_bash(command: str, timeout: int = 15) -> str:
        return runner.run_bash(command, timeout)

    if contrastive:
        run_bash.__doc__ = """TIER 2 CLI TOOL — Run a bash/CLI command inside the workspace sandbox directory.

        PREFER run_bash for:
        1) Running scripts or tests (python3, unittest, pytest).
        2) Checking environment or system info (python3 --version, df, du).
        3) Exact counting, sorting, frequency analysis, or data aggregation over logs, CSVs, or multiple files
           (wc -l, grep -c, awk, sort | uniq -c, python3) instead of reading files manually and counting in your head.

        DO NOT use run_bash for simply reading files (use read_file, NOT cat/head/tail), locating matching lines
        (use search_files, NOT grep/rg), editing or writing files (use edit_file/write_file, NOT sed/awk/echo),
        listing files (use list_files, NOT ls/find), basic arithmetic (use calculator), current time (use get_current_time),
        or TODO database operations (use todo tools, NOT sqlite3).

        Args:
            command: bash command to execute inside the workspace directory
            timeout: max execution time in seconds, 1-30 (default 15)
        """
    else:
        run_bash.__doc__ = """Run a bash/CLI command inside the workspace directory.

        Args:
            command: bash command to execute
            timeout: max execution time in seconds (default 15)
        """

    registry.register(run_bash, tier=2, category="bash")
