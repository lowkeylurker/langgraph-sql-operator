import sqlite3
from pathlib import Path

DEFAULT_SQLITE_TIMEOUT_SECONDS = 5.0


def connect_read_only(db_path: Path) -> sqlite3.Connection:
    """Open an existing SQLite database using a strict URI read-only connection."""
    resolved = db_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Database file not found: {resolved}")

    conn = sqlite3.connect(
        f"{resolved.as_uri()}?mode=ro",
        uri=True,
        timeout=DEFAULT_SQLITE_TIMEOUT_SECONDS,
    )
    conn.row_factory = sqlite3.Row
    return conn


def connect_read_write(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite database in read-write mode with foreign keys enabled."""
    resolved = db_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(resolved, timeout=DEFAULT_SQLITE_TIMEOUT_SECONDS)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn
