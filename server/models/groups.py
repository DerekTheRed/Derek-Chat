"""Group chats. The server passes encrypted keys between members, but can't open them.

A person is "invited", then "joining" once they accept, then "joined" once a member has sent them
the keys. Only joined people are in chat_members, so everyone else is kept out of the messages."""
from config import CHAT_VERSION
from database import new_id, reading, writing
from models.messages import add_message
from services import group_history


def _read_log(conn, chat_id):
    return [row[0] for row in conn.execute("SELECT entry FROM group_log WHERE chat_id = ? ORDER BY number", (chat_id,))]


def _log(conn, chat_id, entry, by, kind, who=None, **details):
    """Adds to the history, if it's allowed and says exactly what the person is doing. Raises ValueError otherwise,
    which undoes everything else too. Returns the history."""
    history = group_history.replay(chat_id, _read_log(conn, chat_id))
    said = history.add(entry or "")
    if said["by"] != by or said["kind"] != kind or said.get("who") != who or any(
            said.get(name) != value for name, value in details.items()):
        raise ValueError("That entry says something else")
    conn.execute("INSERT INTO group_log VALUES (?, ?, ?)", (chat_id, len(history.heads) - 1, entry))
    return history


def get_log(chat_id):
    with reading() as conn:
        return _read_log(conn, chat_id)


def get_log_length(chat_id):
    with reading() as conn:
        return conn.execute("SELECT COUNT(*) FROM group_log WHERE chat_id = ?", (chat_id,)).fetchone()[0]


def start_log(chat_id, user_id, entry):
    """The first entry, from whoever just made the group."""
    with writing() as conn:
        people = conn.execute("SELECT user_id, public_key FROM group_people WHERE chat_id = ?", (chat_id,)).fetchall()
        epoch = conn.execute("SELECT epoch FROM chats WHERE id = ?", (chat_id,)).fetchone()[0]
        if epoch or len(people) != 1 or people[0][0] != user_id:
            raise ValueError("It's too late for that")
        _log(conn, chat_id, entry, user_id, "create", **group_history.fingerprints(people[0][1]))


def claim_group(chat_id, user_id, entry):
    """For when the owner's account was deleted. The next in line signs that they're the owner now."""
    with writing() as conn:
        owner = conn.execute("SELECT owner_id FROM chats WHERE id = ?", (chat_id,)).fetchone()[0]
        before = group_history.replay(chat_id, _read_log(conn, chat_id)).owner
        if owner != user_id or conn.execute("SELECT 1 FROM chat_members WHERE chat_id = ? AND user_id = ?",
                                            (chat_id, before)).fetchone():
            raise ValueError("The owner is still here")
        _log(conn, chat_id, entry, user_id, "claim")
        conn.execute("UPDATE chats SET rekey = 1 WHERE id = ?", (chat_id,))


def log_missing(chat_id, user_id, person_id, entry):
    """Someone's account was deleted without an entry for it, so the owner signs one."""
    with writing() as conn:
        if conn.execute("SELECT 1 FROM group_people WHERE chat_id = ? AND user_id = ?", (chat_id, person_id)).fetchone():
            raise ValueError("They're still here")
        _log(conn, chat_id, entry, user_id, "remove", person_id)
        conn.execute("UPDATE chats SET rekey = 1 WHERE id = ?", (chat_id,))


def ask_for_new_key(chat_id):
    with writing() as conn:
        conn.execute("UPDATE chats SET rekey = 1 WHERE id = ?", (chat_id,))


def _add_event(conn, chat_id, user_id, event):
    """A line in the chat saying what happened, like someone joining."""
    add_message(conn, chat_id, user_id, b"", event)


def set_group_picture(chat_id, user_id, image):
    with writing() as conn:
        conn.execute("""INSERT INTO group_pictures VALUES (?, 1, ?, ?) ON CONFLICT (chat_id) DO UPDATE
                        SET version = version + 1, user_id = excluded.user_id, image = excluded.image""",
                     (chat_id, user_id, image))
        _add_event(conn, chat_id, user_id, "picture")


def get_group_picture(chat_id):
    """(version, who chose it, encrypted picture), or None."""
    with reading() as conn:
        return conn.execute("SELECT version, user_id, image FROM group_pictures WHERE chat_id = ?",
                            (chat_id,)).fetchone()


def get_group_picture_version(chat_id):
    with reading() as conn:
        row = conn.execute("SELECT version FROM group_pictures WHERE chat_id = ?", (chat_id,)).fetchone()
    return row[0] if row else None


def create_group(user_id, public_key):
    """Makes a group with one person in it. It needs a key before anything can be sent."""
    with writing() as conn:
        chat_id = new_id()
        conn.execute("INSERT INTO chats (id, version, is_group, owner_id, rekey) VALUES (?, ?, 1, ?, 1)",
                     (chat_id, CHAT_VERSION, user_id))
        conn.execute("INSERT INTO chat_members (chat_id, user_id) VALUES (?, ?)", (chat_id, user_id))
        conn.execute("INSERT INTO group_people VALUES (?, ?, 'joined', ?, 1)", (chat_id, user_id, public_key))
        return chat_id


def get_group(chat_id):
    """A dictionary, or None if this isn't a group."""
    with reading() as conn:
        row = conn.execute("SELECT title, title_by, owner_id, epoch, rekey, created_at FROM chats "
                           "WHERE id = ? AND is_group", (chat_id,)).fetchone()
    return dict(zip(("title", "title_by", "owner", "epoch", "rekey", "created_at"), row)) if row else None


def set_group_title(chat_id, user_id, title):
    with writing() as conn:
        conn.execute("UPDATE chats SET title = ?, title_by = ? WHERE id = ?", (title, user_id, chat_id))


def get_people(chat_id):
    """A list of (user ID, username, state, public key), in the order they joined."""
    with reading() as conn:
        return conn.execute("""SELECT users.id, users.username, state, public_key
            FROM group_people JOIN users ON users.id = user_id WHERE chat_id = ?
            ORDER BY place IS NULL, place, users.id""", (chat_id,)).fetchall()


def get_group_invites(user_id):
    """Groups this person is invited to or still joining, as (chat ID, state)."""
    with reading() as conn:
        return conn.execute("SELECT chat_id, state FROM group_people WHERE user_id = ? AND state != 'joined'",
                            (user_id,)).fetchall()


def get_group_keys(chat_id, user_id):
    """This person's encrypted copies of the group's keys, oldest first."""
    with reading() as conn:
        return [row[0] for row in conn.execute(
            "SELECT data FROM group_keys WHERE chat_id = ? AND user_id = ? ORDER BY epoch", (chat_id, user_id))]


def invite_person(chat_id, user_id, limit, by, entry):
    """by is the owner, and entry is them signing it. limit is how many people a group can have, counting invites. Returns None, or why they can't be invited."""
    with writing() as conn:
        people = {row[0] for row in conn.execute("SELECT user_id FROM group_people WHERE chat_id = ?", (chat_id,))}
        if user_id in people:
            return "They're already in this group or invited to it"
        if len(people) >= limit:
            return f"Groups can have up to {limit} people"
        conn.execute("INSERT INTO group_people (chat_id, user_id, state) VALUES (?, ?, 'invited')",
                     (chat_id, user_id))
        _log(conn, chat_id, entry, by, "invite", user_id)
    return None


def accept_group(chat_id, user_id, public_key):
    with writing() as conn:
        return conn.execute("UPDATE group_people SET state = 'joining', public_key = ? "
                            "WHERE chat_id = ? AND user_id = ? AND state = 'invited'",
                            (public_key, chat_id, user_id)).rowcount == 1


def set_new_key(chat_id, epoch, keys, by, entry):
    """Starts using a new key. entry is by signing that it's the right one. keys is {user ID: their encrypted copy}, and has to cover exactly the
    people who are in the group. Returns False if that's out of date or someone else did it first."""
    with writing() as conn:
        members = {row[0] for row in conn.execute("SELECT user_id FROM chat_members WHERE chat_id = ?", (chat_id,))}
        if members != set(keys) or not conn.execute(
                "UPDATE chats SET epoch = ?, rekey = 0 WHERE id = ? AND rekey = 1 AND epoch = ?",
                (epoch, chat_id, epoch - 1)).rowcount:
            return False
        conn.executemany("INSERT INTO group_keys VALUES (?, ?, ?, ?)",
                         [(chat_id, epoch, user_id, data) for user_id, data in keys.items()])
        _log(conn, chat_id, entry, by, "epoch", epoch=epoch)
        return True


def welcome(chat_id, user_id, public_key, keys, by, entry):
    """Lets in someone who accepted, signed by a member, with their encrypted copy of every key so far."""
    with writing() as conn:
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
        _log(conn, chat_id, entry, by, "add", user_id, **group_history.fingerprints(public_key))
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
            conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        else:
            conn.execute("UPDATE chats SET owner_id = ? WHERE id = ? AND owner_id = ?",
                         (next_owner[0], chat_id, user_id))
            if removed_by is None:
                _add_event(conn, chat_id, user_id, "left")
            else:
                _add_event(conn, chat_id, removed_by, f"removed:{user_id}")
    return found == 1


def remove_person(chat_id, user_id, removed_by=None, entry=None):
    """entry is whoever did it signing it. Leaving works without one, for devices that don't have the key."""
    with writing() as conn:
        if entry is not None:
            _log(conn, chat_id, entry, removed_by or user_id, "remove", user_id)
        elif removed_by is not None:
            raise ValueError("The owner has to sign that")
        return leave_group(conn, chat_id, user_id, removed_by)