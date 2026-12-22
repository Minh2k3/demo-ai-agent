"""Shared SQLite connection helper for persistent and in-memory world/memory stores."""
import sqlite3


def open_sqlite(db_path: str = "todo.db", persistent: bool = True) -> sqlite3.Connection:
    """Open a SQLite connection (real file when persistent=True, else ':memory:')."""
    conn = sqlite3.connect(db_path if persistent else ":memory:")
    conn.row_factory = sqlite3.Row
    return conn
