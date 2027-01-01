"""Who has blocked whom. It works in chats between two people, and for invites. People who share a group
can still both use it."""
import sqlite3
from contextlib import closing


def _connect():
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_block_table():
    with closing(_connect()) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS blocks (
            user_id INTEGER NOT NULL REFERENCES users(id),
            blocked_id INTEGER NOT NULL REFERENCES users(id),
            PRIMARY KEY (user_id, blocked_id))""")


def set_blocked(user_id, other_id, on):
    with closing(_connect()) as conn, conn:
        if on:
            conn.execute("INSERT OR IGNORE INTO blocks VALUES (?, ?)", (user_id, other_id))
        else:
            conn.execute("DELETE FROM blocks WHERE user_id = ? AND blocked_id = ?", (user_id, other_id))


def get_blocked(user_id):
    """The IDs of everyone this person has blocked."""
    with closing(_connect()) as conn:
        return [other for other, in conn.execute("SELECT blocked_id FROM blocks WHERE user_id = ?", (user_id,))]


def has_blocked(user_id, other_id):
    with closing(_connect()) as conn:
        return conn.execute("SELECT 1 FROM blocks WHERE user_id = ? AND blocked_id = ?",
                            (user_id, other_id)).fetchone() is not None