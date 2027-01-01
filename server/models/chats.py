"""Chats, who's in them, and how far everyone has read."""
from config import CHAT_VERSION
from database import new_id, reading, writing


def create_dm(user_id, other_id, public_key):
    """Returns the new chat's ID, or None if these two already have a chat."""
    with writing() as conn:
        if conn.execute("""SELECT 1 FROM chat_members a JOIN chat_members b ON a.chat_id = b.chat_id
                           JOIN chats ON chats.id = a.chat_id AND is_group = 0
                           WHERE a.user_id = ? AND b.user_id = ?""", (user_id, other_id)).fetchone():
            return None
        chat_id = new_id()
        conn.execute("INSERT INTO chats (id, version, invited_by, public_key) VALUES (?, ?, ?, ?)",
                     (chat_id, CHAT_VERSION, user_id, public_key))
        conn.executemany("INSERT INTO chat_members (chat_id, user_id) VALUES (?, ?)",
                         [(chat_id, user_id), (chat_id, other_id)])
        return chat_id


def get_chat(chat_id):
    """(version, when it was made, invited_by, public_key, key_ciphertext)"""
    with reading() as conn:
        return conn.execute("SELECT version, created_at, invited_by, public_key, key_ciphertext FROM chats WHERE id = ?",
                            (chat_id,)).fetchone()


def accept_invite(chat_id, user_id, key_ciphertext):
    """Saves the ciphertext and deletes the public key. Only works once."""
    with writing() as conn:
        return conn.execute("UPDATE chats SET key_ciphertext = ?, public_key = NULL "
                            "WHERE id = ? AND public_key IS NOT NULL AND invited_by != ?",
                            (key_ciphertext, chat_id, user_id)).rowcount == 1


def delete_key_ciphertext(chat_id, user_id):
    with writing() as conn:
        conn.execute("UPDATE chats SET key_ciphertext = NULL WHERE id = ? AND invited_by = ?", (chat_id, user_id))


def delete_invite(chat_id):
    """Deletes a chat that hasn't been accepted yet. Returns False if it has."""
    with writing() as conn:
        return conn.execute("DELETE FROM chats WHERE id = ? AND public_key IS NOT NULL", (chat_id,)).rowcount == 1


def delete_chat(chat_id):
    """Erases it for everyone. The database erases everything in it too."""
    with writing() as conn:
        conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))


def get_missing_chats(chat_ids):
    """Which of these chats aren't here anymore."""
    with reading() as conn:
        return [chat_id for chat_id in chat_ids
                if conn.execute("SELECT 1 FROM chats WHERE id = ?", (chat_id,)).fetchone() is None]


def get_progress(chat_id):
    """How far each member is: {user ID: {"delivered", "read", "private_read", "reactions_seen"}}"""
    names = "delivered", "read", "private_read", "reactions_seen"
    with reading() as conn:
        return {user_id: dict(zip(names, counts)) for user_id, *counts in conn.execute(
            f"SELECT user_id, {', '.join(names)} FROM chat_members WHERE chat_id = ?", (chat_id,))}


def save_progress(chat_id, user_id, delivered=0, read=0, private_read=0, reactions_seen=0):
    """These only ever go up."""
    with writing() as conn:
        conn.execute("""UPDATE chat_members SET delivered = MAX(delivered, ?), read = MAX(read, ?),
                        private_read = MAX(private_read, ?), reactions_seen = MAX(reactions_seen, ?)
                        WHERE chat_id = ? AND user_id = ?""", (delivered, read, private_read, reactions_seen, chat_id, user_id))


def get_reaction_count(chat_id):
    with reading() as conn:
        return conn.execute("SELECT reaction_count FROM chats WHERE id = ?", (chat_id,)).fetchone()[0]


def get_user_chats(user_id):
    """The IDs of all the chats someone is in, newest first."""
    with reading() as conn:
        return [row[0] for row in conn.execute(
            "SELECT id FROM chats JOIN chat_members ON chat_id = id WHERE user_id = ? ORDER BY created_at DESC, id", (user_id,))]


def get_chat_members(chat_id):
    with reading() as conn:
        return [row[0] for row in conn.execute("SELECT user_id FROM chat_members WHERE chat_id = ?", (chat_id,))]
