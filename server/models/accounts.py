import sqlite3

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from models.chats import erase_chats
from models.groups import leave_group

# I ain't gon comment nothin here. Ts lowkey intuitive

ph = PasswordHasher()  # makes a random salt and stores it inside each record

def init_user_table():
    conn = sqlite3.connect("data/messenger.db")
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_record TEXT NOT NULL
    )""")

    # Added later, so existing databases get the column too
    if "last_active" not in [column[1] for column in cursor.execute("PRAGMA table_info(users)")]:
        cursor.execute("ALTER TABLE users ADD COLUMN last_active TIMESTAMP")

    conn.commit()
    conn.close()

def create_user(username, password_hash):
    conn = sqlite3.connect("data/messenger.db")
    try:
        cursor = conn.execute("""
        INSERT INTO users (username, password_record)
        VALUES (?, ?)
        """,
        (username, ph.hash(password_hash)))
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()  # runs even if the username is taken

def update_login(user_id, username, password_hash):
    """Saves a new username and password together. Raises IntegrityError if the name is taken."""
    conn = sqlite3.connect("data/messenger.db")
    try:
        conn.execute("UPDATE users SET username = ?, password_record = ? WHERE id = ?",
                     (username, ph.hash(password_hash), user_id))
        conn.commit()
    finally:
        conn.close()

def delete_user(user_id):
    """Erases the account and every chat it has with one person, for both. In groups it erases
    their messages and leaves. Returns the IDs of the erased chats."""
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA secure_delete = ON")  # overwrites the old data in the file too
    try:
        with conn:  # everything goes, or nothing does
            conn.execute("BEGIN IMMEDIATE")  # so a new invite can't slip in halfway through
            chat_ids = [row[0] for row in conn.execute("""
                SELECT chat_id FROM chat_members JOIN chats ON chats.id = chat_id
                WHERE user_id = ? AND name IS NULL""", (user_id,))]
            erase_chats(conn, chat_ids)
            # What's left is in groups, including ones they left earlier. Messages keep an empty row,
            # because read receipts count them by position
            theirs = "SELECT id FROM messages WHERE sender_id = ?"
            conn.execute("DELETE FROM reactions WHERE user_id = ?", (user_id,))
            for table in ("reactions", "images"):
                conn.execute(f"DELETE FROM {table} WHERE message_id IN ({theirs})", (user_id,))
            conn.execute("UPDATE messages SET ciphertext = x'', deleted = 1, changes = changes + 1 "
                         "WHERE sender_id = ? AND deleted = 0", (user_id,))
            for group, in conn.execute("SELECT chat_id FROM group_people WHERE user_id = ?",
                                       (user_id,)).fetchall():
                leave_group(conn, group, user_id)
            for table in ("vault_keys", "vault_off", "vaults"):
                conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM blocks WHERE user_id = ? OR blocked_id = ?", (user_id, user_id))
            if conn.execute(theirs, (user_id,)).fetchone():
                # Those empty rows need someone to belong to. Nobody can log in as this or invite it
                conn.execute("UPDATE users SET username = ?, password_record = '', last_active = NULL "
                             "WHERE id = ?", (f"Deleted account {user_id}", user_id))
            else:
                conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return chat_ids
    finally:
        conn.close()

def set_last_active(user_id):
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("UPDATE users SET last_active = CURRENT_TIMESTAMP WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()

def get_last_active(user_id):
    """When the user's app last checked in (UTC), or None."""
    conn = sqlite3.connect("data/messenger.db")
    row = conn.execute("SELECT last_active FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return row[0] if row else None

def get_user_by_id(user_id):
    conn = sqlite3.connect("data/messenger.db")
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))

    user = cursor.fetchone()
    conn.close()
    return user

def get_user_by_username(username):
    conn = sqlite3.connect("data/messenger.db")
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE username = ? AND password_record != ''", (username,))

    user = cursor.fetchone()
    conn.close()
    return user

def check_login(username, password_hash):
    """Returns the user's ID, or None if the username or password is wrong."""
    user = get_user_by_username(username)
    if user is None:
        return None
    try:
        ph.verify(user[2], password_hash)
    except (VerifyMismatchError, InvalidHashError):
        return None
    return user[0]
