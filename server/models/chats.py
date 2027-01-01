import json
import sqlite3

def init_chat_tables():
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")

    # Adds the key exchange columns, including to a database that already exists
    existing = [column[1] for column in cursor.execute("PRAGMA table_info(chats)")]
    for name, kind in [("invited_by", "INTEGER"), ("public_key", "BLOB"), ("key_ciphertext", "BLOB"),
                       # Receipts, as JSON: {user ID: how many of the chat's messages they've got to}
                       ("delivered_to", "TEXT"), ("read_by", "TEXT"),
                       # How many times reactions here have changed, and how far each person has seen
                       ("reaction_count", "INTEGER NOT NULL DEFAULT 0"), ("reactions_seen", "TEXT"),
                       # Only for groups. A chat whose name is NULL is between two people. In a group it's
                       # empty, because the real name is in title, encrypted by whoever title_by is
                       ("name", "TEXT"), ("title", "BLOB"), ("title_by", "INTEGER"), ("owner_id", "INTEGER"),
                       ("epoch", "INTEGER NOT NULL DEFAULT 0"), ("rekey", "INTEGER NOT NULL DEFAULT 0")]:
        if name not in existing:
            cursor.execute(f"ALTER TABLE chats ADD COLUMN {name} {kind}")

    # We got one table that says what chats have what users
    # chat_id isn't exclusive, it'll have a number of entries equal to the amount of users in that chat
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS chat_members (
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id),
    FOREIGN KEY (chat_id) REFERENCES chats(id),
    FOREIGN KEY (user_id) REFERENCES users(id)
    )""")

    conn.commit()
    conn.close()

# Returns the new chat's ID, or None if these two already have a chat
def create_dm(user1_id, user2_id, invited_by=None, public_key=None):
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()

    try:
        cursor.execute("BEGIN IMMEDIATE")  # stops two invites being created at once
        cursor.execute("""
        SELECT 1 FROM chat_members a
        JOIN chat_members b ON a.chat_id = b.chat_id
        JOIN chats ON chats.id = a.chat_id AND chats.name IS NULL
        WHERE a.user_id = ? AND b.user_id = ?
        """,
        (user1_id, user2_id))
        if cursor.fetchone():
            conn.rollback()
            return None

        cursor.execute("INSERT INTO chats (invited_by, public_key) VALUES (?, ?)",
                       (invited_by, public_key))
        chat_id = cursor.lastrowid

        cursor.executemany("""
        INSERT INTO chat_members (chat_id, user_id)
        VALUES (?, ?)
        """,
        [(chat_id, user1_id), (chat_id, user2_id)])

        conn.commit()
        return chat_id

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()

# Returns (invited_by, public_key, key_ciphertext)
def get_key_exchange(chat_id):
    conn = sqlite3.connect("data/messenger.db")
    row = conn.execute("SELECT invited_by, public_key, key_ciphertext FROM chats WHERE id = ?",
                       (chat_id,)).fetchone()
    conn.close()
    return row

# Saves the ciphertext and deletes the public key. Only works once.
def accept_invite(chat_id, user_id, key_ciphertext):
    conn = sqlite3.connect("data/messenger.db")
    changed = conn.execute("""
    UPDATE chats SET key_ciphertext = ?, public_key = NULL
    WHERE id = ? AND public_key IS NOT NULL AND invited_by != ?
    """,
    (key_ciphertext, chat_id, user_id)).rowcount
    conn.commit()
    conn.close()
    return changed == 1

def delete_key_ciphertext(chat_id, user_id):
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("UPDATE chats SET key_ciphertext = NULL WHERE id = ? AND invited_by = ?",
                 (chat_id, user_id))
    conn.commit()
    conn.close()

# Deletes a chat that hasn't been accepted yet (declined or cancelled)
def delete_invite(chat_id):
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # all of it happens, or none of it does
            pending = "SELECT id FROM chats WHERE id = ? AND public_key IS NOT NULL"
            for table in ("vault_off", "chat_members"):
                conn.execute(f"DELETE FROM {table} WHERE chat_id IN ({pending})", (chat_id,))
            return conn.execute("DELETE FROM chats WHERE id = ? AND public_key IS NOT NULL",
                                (chat_id,)).rowcount == 1
    finally:
        conn.close()

# Erases these chats for everyone in them. The caller opens the connection and the transaction
def erase_chats(conn, chat_ids):
    for chat_id in chat_ids:
        for table in ("images", "reactions"):
            conn.execute(f"DELETE FROM {table} WHERE message_id IN "
                         "(SELECT id FROM messages WHERE chat_id = ?)", (chat_id,))
        conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        for table in ("vault_keys", "vault_off", "group_pictures", "group_keys", "group_people", "chat_members"):
            conn.execute(f"DELETE FROM {table} WHERE chat_id = ?", (chat_id,))
        conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))

def delete_chat(chat_id):
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA secure_delete = ON")  # overwrites the old data in the file too
    try:
        with conn:  # everything goes, or nothing does
            erase_chats(conn, [chat_id])
    finally:
        conn.close()

# Which of these chats used to exist here but don't any more
def get_deleted_chats(chat_ids):
    conn = sqlite3.connect("data/messenger.db")
    newest = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'chats'").fetchone()
    existing = {row[0] for row in conn.execute("SELECT id FROM chats")}
    conn.close()
    # IDs above the newest were never made by this database, so nothing is known about them.
    # Without this check, starting with an empty or older database would make apps throw away good keys
    return [i for i in chat_ids if newest and 0 < i <= newest[0] and i not in existing]

# Returns (delivered, read), each a dictionary of user ID -> message count
def get_receipts(chat_id):
    conn = sqlite3.connect("data/messenger.db")
    row = conn.execute("SELECT delivered_to, read_by FROM chats WHERE id = ?", (chat_id,)).fetchone()
    conn.close()
    return tuple({int(user): count for user, count in json.loads(column or "{}").items()}
                 for column in row)

# Returns (how many reaction changes there have been, {user ID: how many of those they've seen})
def get_reaction_counts(chat_id):
    conn = sqlite3.connect("data/messenger.db")
    count, seen = conn.execute("SELECT reaction_count, reactions_seen FROM chats WHERE id = ?",
                               (chat_id,)).fetchone()
    conn.close()
    return count, {int(user): number for user, number in json.loads(seen or "{}").items()}

# column is "delivered_to", "read_by" or "reactions_seen". The count only ever goes up
def save_receipt(chat_id, column, user_id, count):
    if column not in ("delivered_to", "read_by", "reactions_seen"):
        raise ValueError("Not a receipt column")
    path = f'$."{int(user_id)}"'
    conn = sqlite3.connect("data/messenger.db")
    with conn:  # one statement, so two people saving at once can't overwrite each other
        conn.execute(f"""
        UPDATE chats SET {column} = json_set(COALESCE({column}, '{{}}'), ?,
                                             MAX(COALESCE(json_extract({column}, ?), 0), ?))
        WHERE id = ?
        """, (path, path, count, chat_id))
    conn.close()

# Returns a list of all the chats a user is in
def get_user_chats(user_id):
    conn = sqlite3.connect("data/messenger.db")
    cursor = conn.cursor()

    cursor.execute("""
    SELECT chats.id, chats.created_at
    FROM chats
    JOIN chat_members
        ON chats.id = chat_members.chat_id
    WHERE chat_members.user_id = ?
    ORDER BY chats.created_at DESC
    """,
    (user_id,))

    chats = cursor.fetchall()
    conn.close()
    return chats

def get_chat_members(chat_id):
    conn = sqlite3.connect("data/messenger.db")
    cursor = conn.cursor()

    cursor.execute("""
    SELECT user_id
    FROM chat_members
    WHERE chat_id = ?
    """,
    (chat_id,))

    members = cursor.fetchall()
    conn.close()
    return [member[0] for member in members]