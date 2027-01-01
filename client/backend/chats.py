"""Your list of chats, and keeping it up to date."""
import base64
import json
import time
from datetime import datetime
from urllib.error import HTTPError

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import accounts, groups, messages, network, pictures, receipts, settings, state, storage, times, vault
from .mlkem import MLKEM768PrivateKey, MLKEM768PublicKey

# Raise this, and the server's, if a change means that chats from before it can't be opened anymore
CHAT_VERSION = 1
OLD_CHAT = "This chat is from an old version and can't be read"


def forget_chats(chat_ids, erase=True):
    """Removes everything this device saved about chats that are gone. Their keys are only put away if erase is False."""
    changes = {}
    if not erase:
        storage.archive([storage.key_name(f"{kind}{chat_id}") for chat_id in chat_ids for kind in ("", "group_", "pending_")])
    for chat_id in chat_ids:
        state.KEYS.pop(chat_id, None)
        state.RINGS.pop(chat_id, None)
        state.GROUP_NUMBERS.pop(chat_id, None)
        state.LOGS.pop(chat_id, None)
        changes[storage.key_name(f"group_{chat_id}")] = None
        state.READ_SENT.pop(chat_id, None)
        changes[storage.key_name(chat_id)] = changes[storage.key_name(f"pending_{chat_id}")] = None
    if changes:
        storage.save_keys(changes)
        for chat_id in chat_ids:
            settings.set_mute(chat_id, None)
            settings.set_pin(chat_id, False)
        with storage.history_file() as db:
            for table in ("seen", "logs"):
                db.executemany(f"DELETE FROM {table} WHERE chat = ?", [(storage.history_name(chat_id),) for chat_id in chat_ids])
    stored = receipts.read_receipts()
    kept = {name: value for name, value in stored.items() if name not in changes}
    if kept != stored:
        storage.write_private(storage.receipt_file, json.dumps(kept, indent=2))


def _check_keys():
    """Finds saved keys for chats that were deleted, maybe while this app was closed.
    It asks the server instead of comparing with your chats, because keys for
    another account on this computer are kept in the same file."""
    if state.KEYS_CHECKED:
        return
    start = storage.key_name("")
    saved = [name.removeprefix(start).removeprefix("pending_").removeprefix("group_")
             for name in (*storage.read_keys(), *receipts.read_receipts()) if name.startswith(start)]
    chat_ids = sorted({name for name in saved if storage.is_uuid(name)})
    try:
        if chat_ids:
            gone = set(network.api("/chats/deleted", {"ids": chat_ids})["ids"]) - set(state.CHAT_IDS.values())
            forget_chats([chat_id for chat_id in chat_ids if chat_id in gone], erase=False)
        expired = time.time() - storage.ARCHIVE_DAYS * 86400
        storage.save_keys({name: None for name in storage.read_keys() if name.startswith("old:") and int(name.split(":")[1]) < expired})
    except (OSError, ValueError, KeyError, TypeError):
        return  # tries again on the next sync
    state.KEYS_CHECKED = True


def active_label(chat):
    """"Online", "Last active 5 minutes ago", or "" if unknown. For a group, how many people are in it."""
    if chat in state.GROUPS:
        if state.GROUPS[chat]["state"] != "joined":
            return ""
        count = sum(person["state"] == "joined" for person in state.GROUPS[chat]["people"])
        return f"{count} member{'' if count == 1 else 's'}"
    when = state.LAST_ACTIVE.get(chat)
    if not when:
        return ""
    return times.how_long_ago(when, accounts.HEARTBEAT_SECONDS * 2.5, "Online")  # allows for a late or missed heartbeat


def _number_from(source, name, default, most):
    """A setting from the server, if it's one that makes sense."""
    value = source.get(name, default)
    return value if type(value) in (int, float) and 0 <= value <= most else default


def clean_name(name):
    return " ".join("".join(c for c in str(name) if c.isprintable()).split())[:60] or "Someone"


def _tidy(me):
    """Checks the parts of the server's answer that everything else depends on. Raises ValueError if they're wrong."""
    if not isinstance(me, dict) or not isinstance(me.get("chats"), list) or me.get("user_id", state.MY_ID) != state.MY_ID:
        raise ValueError("Not your account")
    me["username"] = clean_name(me["username"])
    chats, ids = [], set()
    for chat in me["chats"]:
        group = chat.get("group")
        if not storage.is_uuid(chat["id"]) or chat["id"] in ids or not all(map(storage.is_uuid, chat["members"])):
            raise ValueError("Bad chat")
        ids.add(chat["id"])
        datetime.fromisoformat(chat["created_at"])
        for when in ("last_message_at", "last_active"):  # these can be None
            if chat.setdefault(when, None):
                datetime.fromisoformat(chat[when])
        if group:
            for person in group["people"]:
                person["name"] = clean_name(person["name"])
                if not storage.is_uuid(person["id"]) or not isinstance(person["state"], str):
                    raise ValueError("Bad person")
            if not isinstance(group["state"], str) or not storage.is_uuid(group["owner"]):
                raise ValueError("Bad group")
            if type(group["epoch"]) is not int or type(group.get("log")) is not int:
                raise ValueError("Bad group")
        chat["name"] = clean_name(chat["name"]) if chat["name"] else ""
        for number in ("unread", "changes"):
            chat[number] = chat.get(number) if type(chat.get(number)) is int else 0
        if type(chat.get("messages")) is not int:
            chat["messages"] = None  # then they're just loaded every time
        call = chat.get("call")
        if call and not (isinstance(call, dict) and isinstance(call.get("id"), str) and storage.is_uuid(call.get("caller"))
                         and isinstance(call.get("people"), list) and "ringing" in call and "ticket" in call):
            chat["call"] = None
        chats.append(chat)
    me["chats"] = chats
    return me


def sync():
    """Fetches your chats and finishes any key exchange. Returns None or an error."""
    accounts.heartbeat()
    try:
        me = _tidy(network.api("/me"))
        state.USERNAME, state.SERVER_VERSION = me["username"], str(me.get("version"))[:20]
        state.PRIVACY.update({name: bool(on) for name, on in (me.get("privacy") or {}).items() if name in state.PRIVACY})
        state.MAX_FILE_BYTES = int(_number_from(me, "max_file_bytes", state.MAX_FILE_BYTES, 2 ** 31))
        state.MAX_MESSAGE_LENGTH = int(_number_from(me, "max_message_length", state.MAX_MESSAGE_LENGTH, 100_000))
        state.FILE_DAYS = _number_from(me, "file_days", 0, 100_000)
        limits = me.get("limits") or {}
        state.LIMITS = {name: limits[name] for name in limits if _number_from(limits, name, None, 1_000_000) is not None}
        state.CAN_CALL = me.get("calls") is True
        state.CAN_WATCH = me.get("live") is True
        state.CAN_PUSH = me.get("push") is True
        notice = me.get("notice")
        state.NOTICE = notice if isinstance(notice, dict) and all(isinstance(notice.get(i), str) for i in ("id", "text")) else None
        state.BLOCKED = {user["id"]: clean_name(user["name"]) for user in me["blocked"]}
        pictures.update_picture(state.MY_ID, me.get("avatar"))
        # Forget invites that were declined or cancelled,
        # and old names of people who changed theirs
        _name_chats(me["chats"])
        current = {chat["id"]: chat["name"] for chat in me["chats"]}
        for name, chat_id in list(state.CHAT_IDS.items()):
            if current.get(chat_id) != name:
                if chat_id not in current:
                    state.KEYS_CHECKED = False  # it was deleted, so its key should go too
                del state.CHAT_IDS[name], state.MEMBERS[name], state.STATUS[name], state.ACTIVITY[name]
                state.UNREAD.pop(name, None)
                state.CHANGES.pop(name, None)
                state.COUNTS.pop(name, None)
                state.LAST_ACTIVE.pop(name, None)
                state.GROUPS.pop(name, None)
        state.CALLS.clear()
        state.CALLS.update({chat["name"]: chat["call"] for chat in me["chats"] if chat.get("call")})
        for chat in me["chats"]:
            chat_id, name = chat["id"], chat["name"]
            state.CHAT_IDS[name] = chat_id
            state.UNREAD[name], state.CHANGES[name], state.COUNTS[name] = chat["unread"], chat["changes"], chat["messages"]
            state.LAST_ACTIVE[name] = chat.get("last_active")
            state.MEMBERS[name] = chat["members"]
            state.ACTIVITY[name] = (chat["last_message_at"], chat["created_at"])
            state.STATUS.setdefault(name, "nokey")
            try:
                _sync_chat(chat_id, name, chat)
            except (ValueError, KeyError, TypeError, IndexError, InvalidTag) as error:  # one bad chat shouldn't stop the rest
                print(f"Couldn't update chat {chat_id}: {error!r}")
        _check_keys()
        if vault.sync_vault(me["vault"]) or any(  # some chats just got their keys, or a name can be opened now
                chat["group"]["shown"] != groups.group_name(chat["id"], chat["group"])
                for chat in me["chats"] if chat.get("group")):
            return sync()
    except OSError as error:
        return network.error_text(error)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Couldn't read the server's answer: {error!r}")
        return "The server sent something unexpected"
    return None


def _dm_key(secret, chat_id, inviter, invited):
    """The chat's key. It depends on who is who, so it only works if the server told you both the same thing."""
    return HKDF(SHA256(), 32, salt=None, info=f"derek-chat dm:{chat_id}:{inviter}:{invited}".encode()).derive(secret)


def has_key(chat_id):
    """True if this device has or had a key for this chat, which nothing from the server may ever replace."""
    stored = storage.read_keys()
    return any(storage.key_name(f"{kind}{chat_id}") in stored for kind in ("", "pending_")) or bool(storage.archived(storage.key_name(chat_id)))


def _sync_chat(chat_id, name, chat):
    if chat.get("group"):
        state.GROUPS[name] = chat["group"]
        state.NAMES.update({person["id"]: person["name"] for person in chat["group"]["people"]})
    if chat.get("version") != CHAT_VERSION:
        state.STATUS[name] = "old"
        return
    stored, pending = (storage.read_keys().get(storage.key_name(f"{kind}{chat_id}")) for kind in ("", "pending_"))
    if not stored:  # the server said it was deleted, but here it is
        for key in storage.archived(storage.key_name(chat_id))[:1]:
            rings = storage.archived(storage.key_name(f"group_{chat_id}"))[:1]
            storage.save_keys({storage.key_name(chat_id): key, **{storage.key_name(f"group_{chat_id}"): ring for ring in rings}})
            stored = storage.to_base64(key)
    # They accepted our invite: get the shared key from it. Only once, or the server could send one that it knows
    if not chat.get("group") and chat["key_ciphertext"] and chat["invited_by"] == state.MY_ID:
        if pending and not stored:
            private_key = MLKEM768PrivateKey.from_seed_bytes(base64.b64decode(pending))
            secret = private_key.decapsulate(base64.b64decode(chat["key_ciphertext"]))
            key = _dm_key(secret, chat_id, state.MY_ID, chat["members"][0])
            stored, pending = storage.to_base64(key), None
            storage.save_keys({storage.key_name(chat_id): key, storage.key_name(f"pending_{chat_id}"): None})  # both at once
        if stored:
            try:
                network.api(f"/chats/{chat_id}/key-ciphertext", method="DELETE")
            except OSError:
                pass  # tries again on the next sync
    if pending and stored:
        storage.save_keys({storage.key_name(f"pending_{chat_id}"): None})
    if stored:
        state.KEYS[chat_id] = base64.b64decode(stored)
    receipts.save_receipt(chat_id, chat.get("receipt"))
    if chat["members"] and not chat.get("group"):
        pictures.update_picture(chat["members"][0], chat.get("avatar"))
    if chat.get("group"):
        pictures.update_group_pictures(chat["group"]["people"])
        state.STATUS[name] = groups.sync_group(chat_id, chat["group"])
        if state.STATUS[name] == "ready":
            pictures.update_group_photo(chat_id, chat["group"].get("picture"))
    elif chat["public_key"]:
        state.STATUS[name] = "waiting" if chat["invited_by"] == state.MY_ID else "invite"
    else:
        state.STATUS[name] = "ready" if chat_id in state.KEYS else "nokey"


def invite(username, sync_key=True):
    """Invites someone to chat. sync_key is whether the server may keep an encrypted copy of your key.
    Returns None, or a message to show."""
    private_key = MLKEM768PrivateKey.generate()
    public_key = private_key.public_key().public_bytes_raw()
    try:
        chat_id = network.api("/invites", {"username": username, "public_key": storage.to_base64(public_key),
                                     "sync_key": sync_key})["chat_id"]
    except OSError as error:
        return network.error_text(error)
    if not storage.is_uuid(chat_id) or chat_id in state.KEYS or has_key(chat_id):
        return "The server sent something unexpected"
    if not sync_key:
        vault.keep_off(chat_id, True)
    storage.save_keys({storage.key_name(f"pending_{chat_id}"): private_key.private_bytes_raw()})
    return sync()


def accept(chat):
    """Accepts an invite: makes the shared key and sends back the ML-KEM ciphertext."""
    chat_id = state.CHAT_IDS[chat]
    if chat in state.GROUPS:
        return groups.accept_group(chat_id)
    if chat_id in state.KEYS or has_key(chat_id):
        return "You already have a key for this chat, so this invite isn't real. Decline it."
    try:
        entry = next((c for c in network.api("/me")["chats"] if c["id"] == chat_id), {})
        public_key = MLKEM768PublicKey.from_public_bytes(base64.b64decode(entry.get("public_key") or ""))
        if entry["invited_by"] != entry["members"][0]:
            raise ValueError
        secret, ciphertext = public_key.encapsulate()
        network.api(f"/chats/{chat_id}/accept", {"key_ciphertext": storage.to_base64(ciphertext)})
    except (ValueError, KeyError, IndexError, TypeError):
        return "That invite is no longer available"
    except OSError as error:
        return network.error_text(error)
    storage.save_keys({storage.key_name(chat_id): _dm_key(secret, chat_id, entry["invited_by"], state.MY_ID)})
    return sync()


def encryption_key(chat):
    """The chat's key as text, for your other devices, or None. Never send this anywhere."""
    key = state.KEYS.get(state.CHAT_IDS.get(chat))
    return storage.to_base64(key) if key else None


def add_key(chat, text):
    """Saves a key copied from another device. Returns None, or a message to show."""
    if state.STATUS[chat] != "nokey":  # never replace a key that works
        return "This device already has this chat's key"
    try:
        key = base64.b64decode("".join(text.split()), validate=True)
    except ValueError:
        key = b""
    if len(key) != 32:
        return "That key isn't complete. Make sure you copied all of it."
    chat_id = state.CHAT_IDS[chat]
    if chat in state.GROUPS:  # it has to match what you joined with
        try:
            if groups.my_public_key(network.api(f"/groups/{chat_id}")) != groups.public_key(key):
                return "That key is for a different chat"
        except OSError as error:
            return network.error_text(error)
        storage.save_keys({storage.key_name(chat_id): key})
        return sync() or sync()  # the second time, its name can be opened
    try:
        listed = [m for m in network.api(f"/chats/{chat_id}/messages") if not m.get("deleted")]
    except OSError as error:
        return network.error_text(error)
    if listed and not any(messages.fits(key, message, chat_id) for message in listed):
        return "That key is for a different chat"
    storage.save_keys({storage.key_name(chat_id): key})
    return sync()


def decline(chat):
    """Declines an invite, or cancels one you sent. Returns None or an error."""
    if chat in state.GROUPS:
        return groups.leave_group(chat)
    try:
        network.api(f"/invites/{state.CHAT_IDS[chat]}", method="DELETE")
    except OSError as error:
        return network.error_text(error)
    return sync()


def delete_chat(chat):
    """Deletes a chat for both people. Returns None, or a message to show."""
    try:
        network.api(f"/chats/{state.CHAT_IDS[chat]}", method="DELETE")
    except OSError as error:
        # 403 means you aren't in it any more, so they deleted it first
        if not (isinstance(error, HTTPError) and error.code == 403):
            return network.error_text(error)
    sync()  # if this fails, the chat is still deleted
    return None


# Each member has a secret of their own, kept in KEYS. It makes the ML-KEM key pair that other members
# encrypt the group's keys to, and the key they sign with, so a second device only needs that one secret to
# get everything. Who's in the group and which keys it has are in a history that the members sign, and nobody is
# ever sent a key because of something only the server says. See group_history.py
def _name_chats(chats):
    """Two chats can't share a name here, so a group with a taken name gets a number after it."""
    for chat in chats:
        if chat.get("group"):
            chat["group"]["shown"] = chat["name"] = groups.group_name(chat["id"], chat["group"])
    taken = set()  # people come first, so a group can't take someone's name
    for chat in sorted(chats, key=lambda chat: (bool(chat.get("group")), chat["created_at"], chat["id"])):
        name, number = chat["name"], 2
        while chat["name"] in taken:
            chat["name"], number = f"{name} ({number})", number + 1
        taken.add(chat["name"])
