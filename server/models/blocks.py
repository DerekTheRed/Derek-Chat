"""Who has blocked whom. It works in chats between two people, and for invites. People who share a group
can still both use it."""
from database import reading, writing


def set_blocked(user_id, other_id, on):
    with writing() as conn:
        if on:
            conn.execute("INSERT OR IGNORE INTO blocks VALUES (?, ?)", (user_id, other_id))
        else:
            conn.execute("DELETE FROM blocks WHERE user_id = ? AND blocked_id = ?", (user_id, other_id))


def get_blocked(user_id):
    """The (ID, username) of everyone this person has blocked."""
    with reading() as conn:
        return conn.execute("SELECT id, username FROM blocks JOIN users ON id = blocked_id WHERE user_id = ?",
                            (user_id,)).fetchall()


def has_blocked(user_id, other_id):
    with reading() as conn:
        return conn.execute("SELECT 1 FROM blocks WHERE user_id = ? AND blocked_id = ?",
                            (user_id, other_id)).fetchone() is not None
