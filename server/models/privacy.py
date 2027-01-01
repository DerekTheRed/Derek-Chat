"""Privacy settings, and how far people have read while their read receipts are off."""
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).parent.parent / "privacy.db"


def connect():
    return sqlite3.connect(DB)


def init_privacy_tables():
    with closing(connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS privacy (
            user_id INTEGER PRIMARY KEY,
            read_receipts INTEGER NOT NULL DEFAULT 1,
            show_online INTEGER NOT NULL DEFAULT 1,
            allow_invites INTEGER NOT NULL DEFAULT 1)""")
        if "allow_invites" not in [column[1] for column in db.execute("PRAGMA table_info(privacy)")]:  # added later
            db.execute("ALTER TABLE privacy ADD COLUMN allow_invites INTEGER NOT NULL DEFAULT 1")
        # Never shown to anyone else. It only keeps your own unread counts right
        db.execute("""CREATE TABLE IF NOT EXISTS private_reads (
            chat_id INTEGER, user_id INTEGER, count INTEGER NOT NULL,
            PRIMARY KEY (chat_id, user_id))""")


def get_privacy(user_id):
    with closing(connect()) as db:
        row = db.execute("SELECT read_receipts, show_online, allow_invites FROM privacy WHERE user_id = ?",
                         (user_id,)).fetchone() or (1, 1, 1)
    return {"read_receipts": bool(row[0]), "show_online": bool(row[1]), "allow_invites": bool(row[2])}


def set_privacy(user_id, read_receipts=None, show_online=None, allow_invites=None):
    """Changes only the settings that aren't None."""
    with closing(connect()) as db, db:
        db.execute("INSERT OR IGNORE INTO privacy (user_id) VALUES (?)", (user_id,))
        db.execute("""UPDATE privacy SET read_receipts = COALESCE(?, read_receipts),
                      show_online = COALESCE(?, show_online),
                      allow_invites = COALESCE(?, allow_invites) WHERE user_id = ?""",
                   (read_receipts, show_online, allow_invites, user_id))


def get_private_read(chat_id, user_id):
    with closing(connect()) as db:
        row = db.execute("SELECT count FROM private_reads WHERE chat_id = ? AND user_id = ?",
                         (chat_id, user_id)).fetchone()
    return row[0] if row else 0


def save_private_read(chat_id, user_id, count):
    with closing(connect()) as db, db:
        db.execute("""INSERT INTO private_reads VALUES (?, ?, ?)
                      ON CONFLICT (chat_id, user_id) DO UPDATE SET count = MAX(count, excluded.count)""",
                   (chat_id, user_id, count))


def delete_private_reads(chat_ids):
    with closing(connect()) as db, db:
        db.executemany("DELETE FROM private_reads WHERE chat_id = ?", [(i,) for i in chat_ids])


def delete_privacy(user_id):
    with closing(connect()) as db, db:
        db.execute("DELETE FROM privacy WHERE user_id = ?", (user_id,))