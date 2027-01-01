import hashlib
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).parent.parent / "tokens.db"


def _run(sql, args=()):
    with closing(sqlite3.connect(DB)) as db, db:
        return db.execute(sql, args).fetchone()


def _hash(token):
    """Only this is stored, so a leaked copy of the database can't be used to log in.
    Tokens are long and random, so unlike passwords they don't need a slow hash."""
    return hashlib.sha256(token.encode()).hexdigest()


def init_token_table():
    _run("CREATE TABLE IF NOT EXISTS server (id INTEGER PRIMARY KEY, server_id TEXT NOT NULL)")
    # Made once, so apps can recognise this server even if its address changes
    _run("INSERT OR IGNORE INTO server VALUES (1, ?)", (secrets.token_hex(16),))

    # One row for each device that's logged in
    _run("""CREATE TABLE IF NOT EXISTS sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_used TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")

    # Before that, all of an account's devices shared one token. Those stay logged in, as one entry
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("PRAGMA secure_delete = ON")  # the old tokens were stored as they are
        if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tokens'").fetchone():
            for user_id, token in db.execute("SELECT user_id, token FROM tokens").fetchall():
                db.execute("INSERT OR IGNORE INTO sessions (user_id, token_hash, name) VALUES (?, ?, ?)",
                           (user_id, _hash(token), "Earlier logins"))
            db.execute("DROP TABLE tokens")


def get_server_id():
    return _run("SELECT server_id FROM server")[0]


def create_session(user_id, name):
    """Logs in one device. Returns its token, which never expires."""
    token = secrets.token_urlsafe(32)
    _run("INSERT INTO sessions (user_id, token_hash, name) VALUES (?, ?, ?)", (user_id, _hash(token), name))
    return token


def get_token_user(token):
    row = _run("SELECT user_id, last_used < datetime('now', '-1 minute') FROM sessions WHERE token_hash = ?",
               (_hash(token),))
    if row and row[1]:  # at most once a minute, since apps check in every few seconds
        _run("UPDATE sessions SET last_used = CURRENT_TIMESTAMP WHERE token_hash = ?", (_hash(token),))
    return row[0] if row else None


def get_sessions(user_id, token):
    """A list of (id, name, created_at, last_used, whether it's the one asking), newest activity first."""
    with closing(sqlite3.connect(DB)) as db:
        return db.execute("""SELECT id, name, created_at, last_used, token_hash = ? AS current
                             FROM sessions WHERE user_id = ? ORDER BY current DESC, last_used DESC, id DESC""",
                          (_hash(token), user_id)).fetchall()


def end_session(user_id, session_id):
    """Logs out one device. Returns False if it isn't this person's, or was already logged out."""
    with closing(sqlite3.connect(DB)) as db, db:
        return db.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?",
                          (session_id, user_id)).rowcount == 1


def end_token(token):
    _run("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def reset_token(user_id, token):
    """Logs out every other device, and gives this one a new token in case the old one leaked."""
    new = secrets.token_urlsafe(32)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user_id, _hash(token)))
        db.execute("UPDATE sessions SET token_hash = ? WHERE token_hash = ?", (_hash(new), _hash(token)))
    return new


def delete_token(user_id):
    """Logs out every device."""
    _run("DELETE FROM sessions WHERE user_id = ?", (user_id,))