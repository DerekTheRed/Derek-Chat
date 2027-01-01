"""The devices that people are logged in on."""
import hashlib
import secrets

from config import UNUSED_DAYS
from database import new_id, reading, writing

_UNUSED = f"-{UNUSED_DAYS} days"


def hash_token(token):
    """Only this is stored, so a leaked copy of the database can't be used to log in.
    Tokens are long and random, so unlike passwords they don't need a slow hash."""
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id, name):
    """Logs in one device. Returns its token."""
    token = secrets.token_urlsafe(32)
    with writing() as conn:
        conn.execute("DELETE FROM sessions WHERE last_used < datetime('now', ?)", (_UNUSED,))
        conn.execute("INSERT INTO sessions (id, user_id, token_hash, name) VALUES (?, ?, ?, ?)",
                     (new_id(), user_id, hash_token(token), name))
    return token


def get_token_user(token):
    with reading() as conn:
        row = conn.execute("SELECT user_id, last_used < datetime('now', '-1 minute') FROM sessions "
                           "WHERE token_hash = ? AND last_used > datetime('now', ?)", (hash_token(token), _UNUSED)).fetchone()
    if row is None:
        return None
    if row[1]:  # at most once a minute, since apps check in every few seconds
        with writing() as conn:
            conn.execute("UPDATE sessions SET last_used = CURRENT_TIMESTAMP WHERE token_hash = ?", (hash_token(token),))
    return row[0]


def get_sessions(user_id, token):
    """A list of (id, name, created_at, last_used, whether it's the one asking), newest activity first."""
    with reading() as conn:
        return conn.execute("""SELECT id, name, created_at, last_used, token_hash = ? AS current
                               FROM sessions WHERE user_id = ? ORDER BY current DESC, last_used DESC, created_at DESC""",
                            (hash_token(token), user_id)).fetchall()


def end_session(user_id, session_id):
    """Logs out one device. Returns False if it isn't this person's, or was already logged out."""
    with writing() as conn:
        return conn.execute("DELETE FROM sessions WHERE id = ? AND user_id = ?", (session_id, user_id)).rowcount == 1


def end_token(token):
    with writing() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))


def reset_token(user_id, token):
    """Logs out every other device, and gives this one a new token in case the last one leaked."""
    new = secrets.token_urlsafe(32)
    with writing() as conn:
        conn.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user_id, hash_token(token)))
        conn.execute("UPDATE sessions SET token_hash = ? WHERE token_hash = ?", (hash_token(new), hash_token(token)))
    return new
