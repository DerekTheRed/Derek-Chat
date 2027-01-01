"""Messages, files and reactions, which are all encrypted."""
from database import reading, writing


def add_message(conn, chat_id, sender_id, ciphertext, event=None):
    """Returns (its ID here, its number in the chat). The caller handles the connection."""
    number = conn.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM messages WHERE chat_id = ?", (chat_id,)).fetchone()[0]
    return conn.execute("INSERT INTO messages (chat_id, number, sender_id, ciphertext, event) VALUES (?, ?, ?, ?, ?)",
                        (chat_id, number, sender_id, ciphertext, event)).lastrowid, number


def _find(conn, chat_id, number):
    """A message's ID here, or 0 if there's no message with this number in the chat."""
    row = conn.execute("SELECT id FROM messages WHERE chat_id = ? AND number = ?", (chat_id, number)).fetchone()
    return row[0] if row else 0


def post_message(chat_id, sender_id, ciphertext, image=None):
    """Returns its number. image is an encrypted photo or file that goes with it."""
    with writing() as conn:
        message_id, number = add_message(conn, chat_id, sender_id, ciphertext)
        if image is not None:
            conn.execute("INSERT INTO images VALUES (?, ?)", (message_id, image))
        return number


def get_image(chat_id, number):
    with reading() as conn:
        row = conn.execute("SELECT image FROM images WHERE message_id = ?", (_find(conn, chat_id, number),)).fetchone()
    return row[0] if row else None


def stored_bytes(user_id):
    """How much space someone's files take up."""
    with reading() as conn:
        return conn.execute("SELECT COALESCE(SUM(length(image)), 0) FROM images JOIN messages "
                            "ON messages.id = message_id WHERE sender_id = ?", (user_id,)).fetchone()[0]


def set_reaction(chat_id, number, user_id, ciphertext):
    """Replaces this person's reaction to a message, or removes it if ciphertext is None.
    Returns False if the message isn't in this chat or was deleted."""
    with writing() as conn:
        message_id = _find(conn, chat_id, number)
        if not conn.execute("SELECT 1 FROM messages WHERE id = ? AND deleted = 0 AND event IS NULL", (message_id,)).fetchone():
            return False
        conn.execute("UPDATE chats SET reaction_count = reaction_count + 1 WHERE id = ?", (chat_id,))
        if ciphertext is None:
            conn.execute("DELETE FROM reactions WHERE message_id = ? AND user_id = ?", (message_id, user_id))
        else:
            conn.execute("""INSERT OR REPLACE INTO reactions (message_id, user_id, ciphertext, number)
                            VALUES (?, ?, ?, (SELECT reaction_count FROM chats WHERE id = ?))""",
                         (message_id, user_id, ciphertext, chat_id))
        return True


def summarize_reactions(chat_id, user_id, seen):
    """(when the newest is from, how many are from other people and have a number above seen)"""
    with reading() as conn:
        return conn.execute("""SELECT MAX(reactions.created_at), COALESCE(SUM(user_id != ? AND reactions.number > ?), 0) FROM reactions
                               JOIN messages ON messages.id = message_id WHERE chat_id = ?""", (user_id, seen, chat_id)).fetchone()


def get_reactions(chat_id):
    """A message's number -> list of (user ID, ciphertext, the reaction's number, when), oldest first."""
    found = {}
    with reading() as conn:
        for message, *reaction in conn.execute("""
                SELECT messages.number, user_id, reactions.ciphertext, reactions.number, reactions.created_at FROM reactions
                JOIN messages ON messages.id = message_id WHERE chat_id = ? ORDER BY reactions.number""", (chat_id,)):
            found.setdefault(message, []).append(tuple(reaction))
    return found


def change_message(chat_id, number, sender_id, ciphertext):
    """Replaces a message's text, or erases it if ciphertext is None.
    Returns False if it isn't this person's message, or it was already deleted."""
    deleting = ciphertext is None
    with writing() as conn:
        message_id = _find(conn, chat_id, number)
        # A deleted message keeps its row, because read receipts count messages by position
        changed = conn.execute("""
            UPDATE messages SET ciphertext = ?, deleted = ?, changes = changes + 1
            WHERE id = ? AND sender_id = ? AND deleted = 0 AND event IS NULL
            AND (? OR id NOT IN (SELECT message_id FROM images))  -- photos can only be deleted
            """, (ciphertext or b"", deleting, message_id, sender_id, deleting)).rowcount == 1
        if changed and deleting:
            conn.execute("DELETE FROM images WHERE message_id = ?", (message_id,))
            conn.execute("DELETE FROM reactions WHERE message_id = ?", (message_id,))
        return changed


def summarize(chat_id, user_id, delivered, read):
    """What /me says about a chat's messages, without loading them. delivered and read are how many of them this person
    has got and seen. Returns (how many there are, how many changes, when the newest is from, how many are unread,
    how many that just got delivered are from someone else, the number of this person's newest one or 0)."""
    with reading() as conn:
        # Messages never lose their place, so the newest one's number is how many there are
        return conn.execute("""
            SELECT COALESCE(MAX(number), 0), COALESCE(SUM(changes), 0), MAX(CASE WHEN deleted = 0 THEN created_at END),
                   COALESCE(SUM(number > ? AND sender_id != ? AND deleted = 0), 0),
                   COALESCE(SUM(number > ? AND sender_id != ?), 0),
                   COALESCE(MAX(CASE WHEN sender_id = ? AND deleted = 0 AND event IS NULL THEN number END), 0)
            FROM messages WHERE chat_id = ?""", (read, user_id, delivered, user_id, user_id, chat_id)).fetchone()


def count_messages(chat_id):
    with reading() as conn:
        return conn.execute("SELECT COALESCE(MAX(number), 0) FROM messages WHERE chat_id = ?", (chat_id,)).fetchone()[0]


def get_messages(chat_id, after=0):
    """The ones whose number is above after. A list of (number, sender's ID, ciphertext, when, changes, deleted, image, event), oldest first. image is None if
    nothing's attached, 1 if there is, or 0 if it was deleted for being too old."""
    with reading() as conn:
        return conn.execute("""
            SELECT number, sender_id, ciphertext, created_at, changes, deleted,
                   (SELECT length(image) > 0 FROM images WHERE message_id = messages.id), event
            FROM messages WHERE chat_id = ? AND number > ? ORDER BY number""", (chat_id, after)).fetchall()


def delete_old_files(days):
    """Wipes photos and files older than this many days. Their messages stay, and say they expired."""
    if days <= 0:
        return 0
    with writing() as conn:
        return conn.execute("""UPDATE images SET image = x'' WHERE length(image) > 0
                               AND message_id IN (SELECT id FROM messages WHERE created_at < datetime('now', ?))""",
                            (f"-{days} days",)).rowcount
