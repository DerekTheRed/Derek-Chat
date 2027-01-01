"""Everyone's chat keys, each encrypted with an account key that only their own devices have.
The server keeps them so a new device needs just that one key, but it can't open them."""
import hashlib

from database import reading, writing


def get_vault_state(user_id):
    """{"id", "version", "off"}. The id changes if the account key does, and is None if there isn't one
    yet. off has the chats whose keys aren't kept here."""
    with reading() as conn:
        row = conn.execute("SELECT proof, version FROM vaults WHERE user_id = ?", (user_id,)).fetchone()
        off = [chat_id for chat_id, in conn.execute("SELECT chat_id FROM vault_off WHERE user_id = ?", (user_id,))]
    return {"id": hashlib.sha256(row[0]).hexdigest() if row else None, "version": row[1] if row else 0, "off": off}


def get_vault(user_id):
    """(proof, {chat ID: encrypted key}), or None."""
    with reading() as conn:
        row = conn.execute("SELECT proof FROM vaults WHERE user_id = ?", (user_id,)).fetchone()
        keys = dict(conn.execute("SELECT chat_id, data FROM vault_keys WHERE user_id = ?", (user_id,)))
    return (row[0], keys) if row else None


def create_vault(user_id, proof, replace=False):
    """Returns False if there already was one. With replace, the old one and its keys are erased instead."""
    with writing() as conn:
        old = conn.execute("SELECT version FROM vaults WHERE user_id = ?", (user_id,)).fetchone()
        if old and not replace:
            return False
        conn.execute("DELETE FROM vault_keys WHERE user_id = ?", (user_id,))
        conn.execute("INSERT OR REPLACE INTO vaults VALUES (?, ?, ?)", (user_id, proof, old[0] + 1 if old else 1))
        return True


def save_vault_key(user_id, chat_id, data, proof_id):
    """Returns the vault's new version, or None if the account key was changed in the meantime or this
    chat's key shouldn't be kept."""
    with writing() as conn:
        row = conn.execute("SELECT proof, version FROM vaults WHERE user_id = ?", (user_id,)).fetchone()
        if row is None or hashlib.sha256(row[0]).hexdigest() != proof_id:
            return None
        if conn.execute("SELECT 1 FROM vault_off WHERE user_id = ? AND chat_id = ?", (user_id, chat_id)).fetchone():
            return None
        conn.execute("INSERT OR REPLACE INTO vault_keys VALUES (?, ?, ?)", (user_id, chat_id, data))
        conn.execute("UPDATE vaults SET version = version + 1 WHERE user_id = ?", (user_id,))
        return row[1] + 1


def forget_vault_key(user_id, chat_id):
    """Erases the copy of a chat's key, and refuses new ones until allow_vault_key()."""
    with writing() as conn:
        conn.execute("INSERT OR IGNORE INTO vault_off VALUES (?, ?)", (user_id, chat_id))
        conn.execute("DELETE FROM vault_keys WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
        conn.execute("UPDATE vaults SET version = version + 1 WHERE user_id = ?", (user_id,))


def allow_vault_key(user_id, chat_id):
    with writing() as conn:
        conn.execute("DELETE FROM vault_off WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))