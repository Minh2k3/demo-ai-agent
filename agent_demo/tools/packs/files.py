"""Tool pack for FileWorld (Tier 1 file operations with contrastive/neutral ACI descriptions)."""
from ...world.filesystem import FileWorld


def register_file_tools(registry, file_world: FileWorld, contrastive: bool = True) -> None:
    """Đăng ký 5 tool thao tác tệp (Tier 1) với mô tả tương phản hoặc trung tính."""

    def list_files(path: str = ".") -> str:
        return file_world.list_files(path)

    def read_file(path: str, start_line: int = 1, end_line: int = 100) -> str:
        return file_world.read_file(path, start_line, end_line)

    def search_files(pattern: str, path: str = ".") -> str:
        return file_world.search_files(pattern, path)

    def edit_file(path: str, old_text: str, new_text: str) -> str:
        return file_world.edit_file(path, old_text, new_text)

    def write_file(path: str, content: str, overwrite: bool = False) -> str:
        return file_world.write_file(path, content, overwrite)

    if contrastive:
        list_files.__doc__ = """List files and folders inside the workspace sandbox.

        ALWAYS use list_files INSTEAD OF run_bash (ls, find, tree) to explore workspace files.

        Args:
            path: relative directory path inside workspace (default '.')
        """
        read_file.__doc__ = """Read a text file inside the workspace with line numbers.

        ALWAYS use read_file INSTEAD OF run_bash (cat, head, tail, nl, less) when inspecting file contents.
        DO NOT use read_file to manually count lines, tally frequencies, sort, or aggregate statistics over logs/CSVs —
        use run_bash (wc, grep -c, sort | uniq -c, awk, python3) for exact counts and aggregations.

        Args:
            path: relative file path inside workspace
            start_line: first line number to read, 1-indexed (default 1)
            end_line: last line number to read, inclusive (default 100)
        """
        search_files.__doc__ = """Search for a text or regex pattern across files in the workspace.

        ALWAYS use search_files INSTEAD OF run_bash (grep, rg, awk) to locate matching lines in workspace files.
        DO NOT use search_files to count occurrences, rank frequencies, or aggregate statistics — use run_bash instead.

        Args:
            pattern: text or regular expression to search for
            path: relative file or directory inside workspace (default '.')
        """
        edit_file.__doc__ = """Edit an existing file using exact search-and-replace.

        ALWAYS use edit_file INSTEAD OF run_bash (sed, awk, perl, echo >, python -c) for targeted edits.
        Read the file with read_file first so old_text matches exactly once.

        Args:
            path: relative file path inside workspace
            old_text: exact existing text to replace (must match uniquely)
            new_text: replacement text
        """
        write_file.__doc__ = """Create a new file or overwrite an entire file inside the workspace.

        ALWAYS use write_file INSTEAD OF run_bash (echo >, cat <<EOF >) when creating or replacing a whole file.
        For small edits to an existing file, prefer edit_file.

        Args:
            path: relative file path inside workspace
            content: full text content to write
            overwrite: set true only when intentionally replacing an existing file
        """
    else:
        list_files.__doc__ = """List files and folders inside the workspace.

        Args:
            path: relative directory path inside workspace (default '.')
        """
        read_file.__doc__ = """Read a text file inside the workspace.

        Args:
            path: relative file path inside workspace
            start_line: first line number to read (default 1)
            end_line: last line number to read (default 100)
        """
        search_files.__doc__ = """Search for a text or regex pattern across workspace files.

        Args:
            pattern: text or regular expression to search for
            path: relative file or directory inside workspace (default '.')
        """
        edit_file.__doc__ = """Replace exact text in an existing workspace file.

        Args:
            path: relative file path inside workspace
            old_text: exact existing text to replace
            new_text: replacement text
        """
        write_file.__doc__ = """Write text content to a file inside the workspace.

        Args:
            path: relative file path inside workspace
            content: full text content to write
            overwrite: set true to overwrite an existing file
        """

    for fn in (list_files, read_file, search_files, edit_file, write_file):
        registry.register(fn, tier=1, category="files")
