"""The account key. There's one random key per account. Every chat key is encrypted with it and kept on the server, so
moving to a new device means copying only this one."""
import base64
import os
from urllib.error import HTTPError

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import chats, messages, network, settings, state, storage


# One random key per account. Every chat key is encrypted with it and kept on the server, so moving
# to a new device means copying only this one.
def _lock_up(key, data, name):
    nonce = os.urandom(12)
    return storage.to_base64(nonce + AESGCM(key).encrypt(nonce, data, f"vault:{state.MY_ID}:{name}".encode()))


def _open_up(key, text, name):
    """The data, or None if this isn't the right key for it."""
    try:
        data = base64.b64decode(text or "")
        return AESGCM(key).decrypt(data[:12], data[12:], f"vault:{state.MY_ID}:{name}".encode())
    except (ValueError, TypeError, InvalidTag):
        return None


def _save_account_key(key):
    """None puts the one that's here away, because only the server says it doesn't work anymore."""
    if key is None:
        storage.archive([storage.key_name(f"account_{state.MY_ID}")])
    state.ACCOUNT_KEY, state.VAULT_STATE = key, "ready" if key else "locked"
    state.VAULT.clear()
    state.VAULT_TRIED.clear()
    storage.save_keys({storage.key_name(f"account_{state.MY_ID}"): key})


def _create_account_key(key):
    """Gives an account its first key. Returns None, or a message to show."""
    _save_account_key(key)  # saved first, so it can't be lost
    try:
        network.api("/me/vault", {"proof": _lock_up(key, b"account key", "proof")})
    except OSError as error:
        if isinstance(error, HTTPError):  # refused, most likely because another device just made one
            _save_account_key(None)
            state.VAULT_STATE = "locked" if error.code == 409 else "missing"
        return network.error_text(error)
    return None


_tried_vaults = set()  # IDs of ones that were tried with keys that had been put away


def keep_off(chat_id, on):
    others = [name for name in state.CLIENT["kept_off"] if name != storage.key_name(chat_id)]
    settings.set_client_setting("kept_off", [*others, storage.key_name(chat_id)] if on else others)


def sync_vault(remote):
    """Keeps the server's encrypted copies up to date, and gets keys this device is missing.
    Returns True if it found any."""
    state.VAULT_OFF.clear()
    for chat_id in remote["off"]:
        if storage.is_uuid(chat_id) and storage.key_name(chat_id) not in state.CLIENT["kept_off"]:
            keep_off(chat_id, True)
    start = storage.key_name("")
    state.VAULT_OFF.update(name.removeprefix(start) for name in state.CLIENT["kept_off"]
                      if isinstance(name, str) and name.startswith(start))
    if state.ACCOUNT_KEY is None:
        saved = storage.read_keys().get(storage.key_name(f"account_{state.MY_ID}"))
        state.ACCOUNT_KEY = base64.b64decode(saved) if saved else None
    try:
        if remote["id"] is None:
            if state.ACCOUNT_KEY is None and not state.NEW_ACCOUNT:
                state.VAULT_STATE = "missing"  # making it failed when you signed up. You can make one in settings
            elif _create_account_key(state.ACCOUNT_KEY or os.urandom(32)) is None:
                state.NEW_ACCOUNT = False
            return False  # the rest happens on the next sync
        if state.ACCOUNT_KEY is None:
            state.VAULT_STATE = "locked"
            put_away = storage.archived(storage.key_name(f"account_{state.MY_ID}"))
            if put_away and remote["id"] not in _tried_vaults:  # it might have been right after all
                _tried_vaults.add(remote["id"])
                proof = network.api("/me/vault")["proof"]
                for key in put_away:
                    if _open_up(key, proof, "proof") == b"account key":
                        _save_account_key(key)
                        break
            return False

        mine = {chat_id: state.KEYS[chat_id] for name, chat_id in state.CHAT_IDS.items()
                if state.STATUS[name] == "ready" and chat_id in state.KEYS and chat_id not in state.VAULT_OFF}
        if state.VAULT == {"id": remote["id"], "version": remote["version"], "keys": mine}:
            return False  # nothing changed here or on another device
        copies = network.api("/me/vault")
        if _open_up(state.ACCOUNT_KEY, copies["proof"], "proof") != b"account key":
            _save_account_key(None)  # it was replaced on another device
            return False
        state.VAULT_STATE, version, found = "ready", remote["version"], {}
        group_ids = {state.CHAT_IDS[name] for name in state.GROUPS}
        for chat_id, key in mine.items():
            copy = _open_up(state.ACCOUNT_KEY, copies["keys"].get(chat_id), chat_id)
            if copy == key:
                continue
            # A group's was already checked with the server. Otherwise, see which one opens the messages
            if copy and chat_id not in group_ids and not _opens_chat(key, chat_id):
                if (chat_id, copy) not in state.VAULT_TRIED:
                    state.VAULT_TRIED.add((chat_id, copy))
                    found[storage.key_name(chat_id)] = copy
            else:
                version = network.api(f"/me/vault/{chat_id}", {
                    "data": _lock_up(state.ACCOUNT_KEY, key, chat_id), "vault_id": remote["id"]}, method="PUT")["version"]
        for name, chat_id in state.CHAT_IDS.items():
            key = state.STATUS[name] == "nokey" and _open_up(state.ACCOUNT_KEY, copies["keys"].get(chat_id), chat_id)
            if key and len(key) == 32 and (chat_id, key) not in state.VAULT_TRIED:
                state.VAULT_TRIED.add((chat_id, key))
                found[storage.key_name(chat_id)] = key
        state.VAULT.update(id=remote["id"], version=version, keys=mine)
        if found:
            storage.save_keys(found)
        return bool(found)
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as error:
        print(f"Couldn't update your saved chat keys: {error!r}")  # tries again on the next sync
        return False


def _opens_chat(key, chat_id):
    """True if this key opens any of a chat's messages."""
    listed = [m for m in network.api(f"/chats/{chat_id}/messages") if not m.get("deleted")]
    return any(messages.fits(key, message, chat_id) for message in listed)


def key_synced(chat):
    """Whether the server keeps an encrypted copy of a chat's key for your other devices.
    None if that can't be chosen right now."""
    if state.VAULT_STATE != "ready" or state.STATUS.get(chat) != "ready":
        return None
    return state.CHAT_IDS[chat] not in state.VAULT_OFF


def set_key_synced(chat, on):
    """Turning it off erases the server's copy, and none of your devices send it again.
    Returns None, or a message to show."""
    try:
        if not on:
            keep_off(state.CHAT_IDS[chat], True)  # first, so it isn't sent again even if this fails
        network.api(f"/me/vault/{state.CHAT_IDS[chat]}", method="POST" if on else "DELETE")
    except OSError as error:
        return network.error_text(error)
    if on:
        keep_off(state.CHAT_IDS[chat], False)
    return chats.sync()


def account_key():
    """Your account key as text, or None if this device doesn't have it. Never send this anywhere."""
    return storage.to_base64(state.ACCOUNT_KEY) if state.ACCOUNT_KEY and state.VAULT_STATE == "ready" else None


def unlock_account(text):
    """Uses an account key copied from another device. Returns None, or a message to show."""
    try:
        key = base64.b64decode("".join(text.split()), validate=True)
    except ValueError:
        key = b""
    if len(key) != 32:
        return "That key isn't complete. Make sure you copied all of it."
    try:
        copies = network.api("/me/vault")
    except OSError as error:
        return network.error_text(error)
    if _open_up(key, copies["proof"], "proof") != b"account key":
        return "That isn't this account's key"
    _save_account_key(key)
    return chats.sync()


def new_account_key():
    """Makes an account key, replacing the old one if there was one, for when it's lost or leaked. Your
    other devices need the new one, and chats whose keys aren't on any device stay locked.
    Returns None, or a message to show."""
    if state.VAULT_STATE == "missing":
        return _create_account_key(os.urandom(32)) or chats.sync()
    key = os.urandom(32)
    try:
        network.api("/me/vault", {"proof": _lock_up(key, b"account key", "proof")}, method="PUT")
    except OSError as error:
        return network.error_text(error)
    _save_account_key(key)
    return chats.sync()
