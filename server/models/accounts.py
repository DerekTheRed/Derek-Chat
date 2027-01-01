"""People's accounts."""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from database import new_id, reading, writing
from models.groups import leave_group

ph = PasswordHasher()  # makes a random salt and stores it inside each record
_NOBODY = ph.hash("nobody")


def create_user(username, password_hash):
    """Raises IntegrityError if the name is taken."""
    record = ph.hash(password_hash)  # first, because it's slow and nobody else can write in the meantime
    with writing() as conn:
        user_id = new_id()
        conn.execute("INSERT INTO users (id, username, password_record) VALUES (?, ?, ?)", (user_id, username, record))
        return user_id


def update_login(user_id, username, password_hash):
    """Saves a new username and password together. Raises IntegrityError if the name is taken."""
    record = ph.hash(password_hash)
    with writing() as conn:
        conn.execute("UPDATE users SET username = ?, password_record = ? WHERE id = ?", (username, record, user_id))


def delete_user(user_id):
    """Erases the account and every chat it has with one person, for both. In groups it erases
    their messages and leaves."""
    with writing() as conn:
        conn.execute("DELETE FROM chats WHERE is_group = 0 AND id IN (SELECT chat_id FROM chat_members WHERE user_id = ?)",
                     (user_id,))
        # What's left is in groups, including ones they left earlier. Messages keep an empty row,
        # because read receipts count them by position
        for table in ("reactions", "images"):
            conn.execute(f"DELETE FROM {table} WHERE message_id IN (SELECT id FROM messages WHERE sender_id = ?)", (user_id,))
        conn.execute("UPDATE messages SET ciphertext = x'', deleted = 1, changes = changes + 1 "
                     "WHERE sender_id = ? AND deleted = 0", (user_id,))
        for group, in conn.execute("SELECT chat_id FROM group_people WHERE user_id = ?", (user_id,)).fetchall():
            leave_group(conn, group, user_id)
        if conn.execute("SELECT 1 FROM messages WHERE sender_id = ?", (user_id,)).fetchone():
            # Those empty rows need someone to belong to. Nobody can log in as this or invite it
            for table in ("sessions", "privacy", "avatars", "reactions", "vaults", "vault_keys", "vault_off"):
                conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM blocks WHERE user_id = ? OR blocked_id = ?", (user_id, user_id))
            conn.execute("UPDATE users SET username = ?, password_record = '', last_active = NULL WHERE id = ?",
                         (f"Deleted account {user_id[:8]}", user_id))
        else:
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


def set_last_active(user_id):
    with writing() as conn:
        conn.execute("UPDATE users SET last_active = CURRENT_TIMESTAMP WHERE id = ?", (user_id,))


def get_last_active(user_id):
    """When the user's app last checked in (UTC), or None."""
    with reading() as conn:
        row = conn.execute("SELECT last_active FROM users WHERE id = ?", (user_id,)).fetchone()
    return row[0] if row else None


def get_username(user_id):
    """None if there's nobody with that ID."""
    with reading() as conn:
        row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
    return row[0] if row else None


def find_user(username):
    """Someone's ID, or None."""
    with reading() as conn:
        row = conn.execute("SELECT id FROM users WHERE username = ? AND password_record != ''", (username,)).fetchone()
    return row[0] if row else None


def check_login(username, password_hash):
    """Returns the user's ID, or None if the username or password is wrong."""
    with reading() as conn:
        user_id, record = conn.execute("SELECT id, password_record FROM users WHERE username = ?",
                                       (username,)).fetchone() or (None, _NOBODY)
    try:  # takes as long for a name that doesn't exist, so it doesn't give away which ones do
        ph.verify(record, password_hash)
    except (VerifyMismatchError, InvalidHashError):
        return None
    return user_id
