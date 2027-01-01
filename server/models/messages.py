import sqlite3

def init_message_table():
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()

    # Every message is encrypted, and only the clients have the keys. Timestamps are stored on the server
    # Every message has an ID
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    sender_id INTEGER NOT NULL,
    ciphertext BLOB NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (chat_id) REFERENCES chats(id),
    FOREIGN KEY (sender_id) REFERENCES users(id)
    )""")

    # Added later, so databases made before editing and deleting get them too
    existing = [column[1] for column in cursor.execute("PRAGMA table_info(messages)")]
    if "changes" not in existing:  # how many times it's been edited or deleted
        cursor.execute("ALTER TABLE messages ADD COLUMN changes INTEGER NOT NULL DEFAULT 0")
    if "deleted" not in existing:
        cursor.execute("ALTER TABLE messages ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")

    if "event" not in existing:  # set when it isn't from a person, like "joined" or "removed:5"
        cursor.execute("ALTER TABLE messages ADD COLUMN event TEXT")
    # Calls used to leave a readable line here. Apps now send an encrypted one, so the old ones are erased.
    # Their empty rows stay, because read receipts count messages by position
    cursor.execute("PRAGMA secure_delete = ON")
    cursor.execute("UPDATE messages SET event = NULL, ciphertext = x'', deleted = 1, changes = changes + 1 "
                   "WHERE event = 'call' OR event LIKE 'call!_%' ESCAPE '!'")

    # Encrypted photos, kept apart so loading a chat doesn't load every photo in it
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS images (
    message_id INTEGER PRIMARY KEY,
    image BLOB NOT NULL,
    FOREIGN KEY (message_id) REFERENCES messages(id)
    )""")

    # One row per person per message, holding all their reactions to it, encrypted together
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS reactions (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    ciphertext BLOB NOT NULL,
    PRIMARY KEY (message_id, user_id),
    FOREIGN KEY (message_id) REFERENCES messages(id)
    )""")

    existing = [column[1] for column in cursor.execute("PRAGMA table_info(reactions)")]
    if "number" not in existing:  # the chat's reaction_count when it was added
        cursor.execute("ALTER TABLE reactions ADD COLUMN number INTEGER NOT NULL DEFAULT 0")
        cursor.execute("ALTER TABLE reactions ADD COLUMN created_at TIMESTAMP")

    conn.commit()
    conn.close()

def post_message(chat_id, sender_id, ciphertext):
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()

    try:
        cursor.execute("""
        INSERT INTO messages (chat_id, sender_id, ciphertext)
        VALUES (?, ?, ?)
        """,
        (chat_id, sender_id, ciphertext))

        message_id = cursor.lastrowid
        conn.commit()
        return message_id

    finally:
        conn.close()

def post_image(chat_id, sender_id, ciphertext, image):
    """Saves a photo and the message it belongs to. Both are encrypted."""
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # both are saved, or neither is
            message_id = conn.execute(
                "INSERT INTO messages (chat_id, sender_id, ciphertext) VALUES (?, ?, ?)",
                (chat_id, sender_id, ciphertext)).lastrowid
            conn.execute("INSERT INTO images VALUES (?, ?)", (message_id, image))
        return message_id
    finally:
        conn.close()

def get_image(chat_id, message_id):
    conn = sqlite3.connect("data/messenger.db")
    row = conn.execute("""
    SELECT image FROM images JOIN messages ON messages.id = images.message_id
    WHERE messages.id = ? AND messages.chat_id = ?
    """, (message_id, chat_id)).fetchone()
    conn.close()
    return row[0] if row else None

def set_reactions(chat_id, message_id, user_id, ciphertext):
    """Replaces this person's reactions to a message, or removes them if ciphertext is None.
    Returns False if the message isn't in this chat or was deleted."""
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")  # so the message can't be deleted halfway through
            if not conn.execute("SELECT 1 FROM messages WHERE id = ? AND chat_id = ? AND deleted = 0 "
                                "AND event IS NULL",
                                (message_id, chat_id)).fetchone():
                return False
            conn.execute("UPDATE chats SET reaction_count = reaction_count + 1 WHERE id = ?", (chat_id,))
            if ciphertext is None:
                conn.execute("DELETE FROM reactions WHERE message_id = ? AND user_id = ?",
                             (message_id, user_id))
            else:
                conn.execute("""
                INSERT INTO reactions (message_id, user_id, ciphertext, number, created_at)
                VALUES (?, ?, ?, (SELECT reaction_count FROM chats WHERE id = ?), CURRENT_TIMESTAMP)
                ON CONFLICT (message_id, user_id) DO UPDATE SET ciphertext = excluded.ciphertext,
                    number = excluded.number, created_at = excluded.created_at
                """, (message_id, user_id, ciphertext, chat_id))
            return True
    finally:
        conn.close()

def get_reactions(chat_id):
    """Message ID -> list of (user ID, ciphertext, number, when)."""
    conn = sqlite3.connect("data/messenger.db")
    rows = conn.execute("""
    SELECT reactions.message_id, reactions.user_id, reactions.ciphertext,
           reactions.number, reactions.created_at
    FROM reactions JOIN messages ON messages.id = reactions.message_id
    WHERE messages.chat_id = ? ORDER BY reactions.rowid
    """, (chat_id,)).fetchall()
    conn.close()
    found = {}
    for message_id, *reaction in rows:
        found.setdefault(message_id, []).append(tuple(reaction))
    return found

def change_message(chat_id, message_id, sender_id, ciphertext):
    """Replaces a message's text, or erases it if ciphertext is None.
    Returns False if it isn't this person's message, or it was already deleted."""
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA secure_delete = ON")  # overwrites the old text in the file too
    cursor = conn.cursor()

    try:
        # A deleted message keeps its row, because read receipts count messages by position
        cursor.execute("""
        UPDATE messages
        SET ciphertext = ?, deleted = ?, changes = changes + 1
        WHERE id = ? AND chat_id = ? AND sender_id = ? AND deleted = 0 AND event IS NULL
        AND (? OR id NOT IN (SELECT message_id FROM images))  -- photos can only be deleted
        """,
        (ciphertext or b"", ciphertext is None, message_id, chat_id, sender_id, ciphertext is None))

        changed = cursor.rowcount == 1
        if changed and ciphertext is None:
            cursor.execute("DELETE FROM images WHERE message_id = ?", (message_id,))
            cursor.execute("DELETE FROM reactions WHERE message_id = ?", (message_id,))
        conn.commit()
        return changed

    finally:
        conn.close()

def get_messages(chat_id):
    conn = sqlite3.connect("data/messenger.db")
    cursor = conn.cursor()

    cursor.execute("""
    SELECT id, sender_id, ciphertext, created_at, changes, deleted,
           -- NULL if nothing's attached, 1 if there is, 0 if it was deleted for being too old
           (SELECT length(image) > 0 FROM images WHERE message_id = messages.id), event
    FROM messages
    WHERE chat_id = ?
    ORDER BY created_at ASC, id ASC
    """,
    (chat_id,))

    messages = cursor.fetchall()
    conn.close()
    return messages

def delete_old_files(days):
    """Wipes photos and files older than this many days. Their messages stay, and say they expired."""
    if days <= 0:
        return 0
    conn = sqlite3.connect("data/messenger.db", timeout=30)
    conn.execute("PRAGMA secure_delete = ON")
    try:
        with conn:
            return conn.execute("""
            UPDATE images SET image = x''
            WHERE length(image) > 0
            AND message_id IN (SELECT id FROM messages WHERE created_at < datetime('now', ?))
            """, (f"-{days} days",)).rowcount
    finally:
        conn.close()

def allow_shrinking():
    """Lets the database file get smaller. Takes a while on a big database, but only ever happens once."""
    conn = sqlite3.connect("data/messenger.db", timeout=30)
    try:
        if conn.execute("PRAGMA auto_vacuum").fetchone()[0] != 2:
            conn.execute("PRAGMA auto_vacuum = INCREMENTAL")
            conn.execute("VACUUM")
    finally:
        conn.close()

def shrink():
    """Gives space left by deleted things back to the disk, a little at a time so nobody has to wait."""
    conn = sqlite3.connect("data/messenger.db", timeout=30)
    try:
        while conn.execute("PRAGMA freelist_count").fetchone()[0] > 0:
            before = conn.execute("PRAGMA page_count").fetchone()[0]
            conn.execute("PRAGMA incremental_vacuum(2000)").fetchall()
            if conn.execute("PRAGMA page_count").fetchone()[0] >= before:
                break
    finally:
        conn.close()