"""Group chats. The server passes encrypted keys between members, but can't open them.

A person is "invited", then "joining" once they accept, then "joined" once a member has sent them
the keys. Only joined people are in chat_members, so everyone else is kept out of the messages."""
import sqlite3
from contextlib import closing

from models.chats import erase_chats



def _connect():
    conn = sqlite3.connect("data/messenger.db")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA secure_delete = ON")
    return conn


def init_group_tables():
    with closing(_connect()) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS group_people (
            chat_id INTEGER NOT NULL REFERENCES chats(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            state TEXT NOT NULL,
            public_key BLOB,
            place INTEGER,  -- the order people joined in
            PRIMARY KEY (chat_id, user_id))""")
        # A group's key changes when someone leaves. Each change is an epoch, counting from 1.
        # Every member has their own encrypted copy of every epoch's key
        conn.execute("""CREATE TABLE IF NOT EXISTS group_keys (
            chat_id INTEGER NOT NULL REFERENCES chats(id),
            epoch INTEGER NOT NULL,
            user_id INTEGER NOT NULL REFERENCES users(id),
            data BLOB NOT NULL,
            PRIMARY KEY (chat_id, epoch, user_id))""")
        # Encrypted with the group's key. user_id is whoever chose it, which is needed to open it
        conn.execute("""CREATE TABLE IF NOT EXISTS group_pictures (
            chat_id INTEGER PRIMARY KEY REFERENCES chats(id),
            version INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            image BLOB NOT NULL)""")


def _add_event(conn, chat_id, user_id, event):
    """A line in the chat saying what happened, like someone joining."""
    conn.execute("INSERT INTO messages (chat_id, sender_id, ciphertext, event) VALUES (?, ?, x'', ?)",
                 (chat_id, user_id, event))


def set_group_picture(chat_id, user_id, image):
    with closing(_connect()) as conn, conn:
        conn.execute("""INSERT INTO group_pictures VALUES (?, 1, ?, ?) ON CONFLICT (chat_id) DO UPDATE
                        SET version = version + 1, user_id = excluded.user_id, image = excluded.image""",
                     (chat_id, user_id, image))
        _add_event(conn, chat_id, user_id, "picture")


def get_group_picture(chat_id):
    """(version, who chose it, encrypted picture), or None."""
    with closing(_connect()) as conn:
        return conn.execute("SELECT version, user_id, image FROM group_pictures WHERE chat_id = ?",
                            (chat_id,)).fetchone()


def get_group_picture_version(chat_id):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT version FROM group_pictures WHERE chat_id = ?", (chat_id,)).fetchone()
    return row[0] if row else None


def create_group(user_id, public_key):
    """Makes a group with one person in it. It needs a key before anything can be sent."""
    with closing(_connect()) as conn, conn:
        chat_id = conn.execute("INSERT INTO chats (name, owner_id, rekey) VALUES ('', ?, 1)",
                               (user_id,)).lastrowid
        conn.execute("INSERT INTO chat_members (chat_id, user_id) VALUES (?, ?)", (chat_id, user_id))
        conn.execute("INSERT INTO group_people VALUES (?, ?, 'joined', ?, 1)", (chat_id, user_id, public_key))
        return chat_id


def get_group(chat_id):
    """A dictionary, or None if this isn't a group."""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT name, title, title_by, owner_id, epoch, rekey, created_at FROM chats "
                           "WHERE id = ? AND name IS NOT NULL", (chat_id,)).fetchone()
    return dict(zip(("name", "title", "title_by", "owner", "epoch", "rekey", "created_at"), row)) if row else None


def set_group_title(chat_id, user_id, title):
    """Saves the encrypted name, and wipes the readable one that older groups had."""
    with closing(_connect()) as conn, conn:
        conn.execute("UPDATE chats SET title = ?, title_by = ?, name = '' WHERE id = ?", (title, user_id, chat_id))


def get_people(chat_id):
    """A list of (user ID, username, state, public key), in the order they joined."""
    with closing(_connect()) as conn:
        return conn.execute("""SELECT users.id, users.username, state, public_key
            FROM group_people JOIN users ON users.id = user_id WHERE chat_id = ?
            ORDER BY place IS NULL, place, users.id""", (chat_id,)).fetchall()


def get_group_invites(user_id):
    """Groups this person is invited to or still joining, as (chat ID, state)."""
    with closing(_connect()) as conn:
        return conn.execute("SELECT chat_id, state FROM group_people WHERE user_id = ? AND state != 'joined'",
                            (user_id,)).fetchall()


def get_group_keys(chat_id, user_id):
    """This person's encrypted copies of the group's keys, oldest first."""
    with closing(_connect()) as conn:
        return [row[0] for row in conn.execute(
            "SELECT data FROM group_keys WHERE chat_id = ? AND user_id = ? ORDER BY epoch", (chat_id, user_id))]


def invite_person(chat_id, user_id, limit):
    """limit is how many people a group can have, counting invites. Returns None, or why they can't be invited."""
    with closing(_connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        people = {row[0] for row in conn.execute("SELECT user_id FROM group_people WHERE chat_id = ?", (chat_id,))}
        if user_id in people:
            return "They're already in this group or invited to it"
        if len(people) >= limit:
            return f"Groups can have up to {limit} people"
        conn.execute("INSERT INTO group_people (chat_id, user_id, state) VALUES (?, ?, 'invited')",
                     (chat_id, user_id))
    return None


def accept_group(chat_id, user_id, public_key):
    with closing(_connect()) as conn, conn:
        return conn.execute("UPDATE group_people SET state = 'joining', public_key = ? "
                            "WHERE chat_id = ? AND user_id = ? AND state = 'invited'",
                            (public_key, chat_id, user_id)).rowcount == 1


def set_new_key(chat_id, epoch, keys):
    """Starts using a new key. keys is {user ID: their encrypted copy}, and has to cover exactly the
    people who are in the group. Returns False if that's out of date or someone else did it first."""
    with closing(_connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        members = {row[0] for row in conn.execute("SELECT user_id FROM chat_members WHERE chat_id = ?", (chat_id,))}
        if members != set(keys) or not conn.execute(
                "UPDATE chats SET epoch = ?, rekey = 0 WHERE id = ? AND rekey = 1 AND epoch = ?",
                (epoch, chat_id, epoch - 1)).rowcount:
            return False
        conn.executemany("INSERT INTO group_keys VALUES (?, ?, ?, ?)",
                         [(chat_id, epoch, user_id, data) for user_id, data in keys.items()])
        return True


def welcome(chat_id, user_id, public_key, keys):
    """Lets in someone who accepted, with their encrypted copy of every key so far."""
    with closing(_connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        epoch, rekey = conn.execute("SELECT epoch, rekey FROM chats WHERE id = ?", (chat_id,)).fetchone()
        if rekey or len(keys) != epoch or not conn.execute("""
                UPDATE group_people SET state = 'joined',
                    place = (SELECT COALESCE(MAX(place), 0) + 1 FROM group_people WHERE chat_id = ?)
                WHERE chat_id = ? AND user_id = ? AND state = 'joining' AND public_key = ?""",
                (chat_id, chat_id, user_id, public_key)).rowcount:
            return False
        conn.execute("INSERT INTO chat_members (chat_id, user_id) VALUES (?, ?)", (chat_id, user_id))
        conn.executemany("INSERT INTO group_keys VALUES (?, ?, ?, ?)",
                         [(chat_id, i, user_id, data) for i, data in enumerate(keys, 1)])
        _add_event(conn, chat_id, user_id, "joined")
        return True


def leave_group(conn, chat_id, user_id, removed_by=None):
    """Takes someone out, whatever state they're in. The caller handles the connection."""
    for table in ("group_keys", "vault_keys", "vault_off"):
        conn.execute(f"DELETE FROM {table} WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))
    found = conn.execute("DELETE FROM group_people WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)).rowcount
    if conn.execute("DELETE FROM chat_members WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)).rowcount:
        # They knew the key, so nothing can be sent until there's a new one
        conn.execute("UPDATE chats SET rekey = 1 WHERE id = ?", (chat_id,))
        next_owner = conn.execute("SELECT user_id FROM group_people WHERE chat_id = ? AND state = 'joined' "
                                  "ORDER BY place LIMIT 1", (chat_id,)).fetchone()
        if next_owner is None:  # that was the last person
            erase_chats(conn, [chat_id])
        else:
            conn.execute("UPDATE chats SET owner_id = ? WHERE id = ? AND owner_id = ?",
                         (next_owner[0], chat_id, user_id))
            if removed_by is None:
                _add_event(conn, chat_id, user_id, "left")
            else:
                _add_event(conn, chat_id, removed_by, f"removed:{user_id}")
    return found == 1


def remove_person(chat_id, user_id, removed_by=None):
    with closing(_connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        return leave_group(conn, chat_id, user_id, removed_by)