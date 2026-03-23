"""SQLite database operations for mail storage."""
import sqlite3
import os
from datetime import datetime, timezone
from config import DB_PATH


def get_db() -> sqlite3.Connection:
    """Get a database connection with WAL mode for concurrency."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS emails (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            sender      TEXT NOT NULL,
            recipient   TEXT NOT NULL COLLATE NOCASE,
            subject     TEXT DEFAULT '',
            body_text   TEXT DEFAULT '',
            body_html   TEXT DEFAULT '',
            links       TEXT DEFAULT '[]',
            received_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_recipient
        ON emails (recipient, received_at DESC)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_received_at
        ON emails (received_at)
    """)
    conn.commit()
    conn.close()


def store_email(sender: str, recipient: str, subject: str,
                body_text: str, body_html: str, links_json: str) -> int:
    """Store a received email. Returns the row id."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = get_db()
    cur = conn.execute(
        """INSERT INTO emails (sender, recipient, subject, body_text, body_html, links, received_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (sender, recipient.lower(), subject, body_text, body_html, links_json, now)
    )
    conn.commit()
    row_id = cur.lastrowid
    conn.close()
    return row_id


def fetch_latest(recipient: str, search: str = None) -> dict | None:
    """Fetch the most recent email for a recipient, optionally filtered by keyword."""
    conn = get_db()
    if search:
        row = conn.execute(
            """SELECT * FROM emails
               WHERE recipient = ?
                 AND (body_text LIKE ? OR body_html LIKE ? OR subject LIKE ?)
               ORDER BY received_at DESC LIMIT 1""",
            (recipient.lower(), f"%{search}%", f"%{search}%", f"%{search}%")
        ).fetchone()
    else:
        row = conn.execute(
            """SELECT * FROM emails
               WHERE recipient = ?
               ORDER BY received_at DESC LIMIT 1""",
            (recipient.lower(),)
        ).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_by_recipient(recipient: str) -> int:
    """Delete all emails for a recipient. Returns count deleted."""
    conn = get_db()
    cur = conn.execute(
        "DELETE FROM emails WHERE recipient = ?",
        (recipient.lower(),)
    )
    conn.commit()
    count = cur.rowcount
    conn.close()
    return count


def cleanup_old(max_age_minutes: int) -> int:
    """Delete emails older than max_age_minutes. Returns count deleted."""
    conn = get_db()
    cur = conn.execute(
        "DELETE FROM emails WHERE received_at < datetime('now', ?)",
        (f"-{max_age_minutes} minutes",)
    )
    conn.commit()
    count = cur.rowcount
    conn.close()
    return count


# Initialize on import
init_db()
