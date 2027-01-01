"""Group chats and their keys."""
import base64
import hashlib
import json
import os
from urllib.error import HTTPError

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import chats, encryption, group_history, network, safety, state, storage, vault
from .mlkem import MLKEM768PrivateKey, MLKEM768PublicKey


def _load_ring(chat_id):
    if chat_id not in state.RINGS:
        saved = storage.saved_text(storage.key_name(f"group_{chat_id}"))
        state.RINGS[chat_id] = {int(epoch): base64.b64decode(key) for epoch, key in json.loads(saved or "{}").items()}
        with storage.history_file() as db:
            row = db.execute("SELECT entries FROM logs WHERE chat = ?", (storage.history_name(chat_id),)).fetchone()
        if row:
            state.LOGS[chat_id] = group_history.replay(chat_id, json.loads(row[0]))


def group_name(chat_id, group):
    """The group's name, or "sam's group" if this device can't open it yet."""
    _load_ring(chat_id)
    try:
        name = encryption.unseal(None, base64.b64decode(group["title"] or ""), chat_id, group["title_by"], encryption.GROUP_NAME).decode()
        name = " ".join("".join(c for c in name if c.isprintable()).split())[:40]
        if name:
            return name
    except (KeyError, ValueError, TypeError, InvalidTag):
        pass
    owner = next((person["name"] for person in group["people"] if person["id"] == group["owner"]), "Someone")
    return f"{owner}'s group"


def _set_group_name(chat_id, name):
    # Padded to one size, so its length doesn't show
    data = encryption.seal(name.encode().ljust(160), chat_id, encryption.GROUP_NAME)
    network.api(f"/groups/{chat_id}/name", {"ciphertext": storage.to_base64(data)}, method="PUT")


def _member_key(secret):
    return MLKEM768PrivateKey.from_seed_bytes(hashlib.sha512(b"group-member:" + secret).digest())


def public_key(secret):
    """What other members see: the key for encrypting to you, then the one for checking your signatures."""
    return _member_key(secret).public_key().public_bytes_raw() + group_history.signing_key(secret).public_key().public_bytes_raw()


def my_public_key(details):
    return next((base64.b64decode(p["public_key"] or "") for p in details["people"] if p["id"] == state.MY_ID), None)


def _wrap(key, epoch, public_key, chat_id, user_id):
    """Encrypts one of the group's keys so only this member can open it."""
    secret, ciphertext = MLKEM768PublicKey.from_public_bytes(public_key[:group_history.BOX_KEY]).encapsulate()
    nonce = os.urandom(12)
    return storage.to_base64(ciphertext + nonce + AESGCM(secret).encrypt(nonce, key, f"group-key:{chat_id}:{epoch}:{user_id}".encode()))


def _unwrap(epoch, text, private_key, chat_id, commitment):
    """Raises an error if it isn't the key that a member signed."""
    data = base64.b64decode(text)
    secret = private_key.decapsulate(data[:1088])
    key = AESGCM(secret).decrypt(data[1088:1100], data[1100:], f"group-key:{chat_id}:{epoch}:{state.MY_ID}".encode())
    if len(key) != 32 or group_history.commitment(key) != commitment:
        raise ValueError("Bad key")
    return key


def _save_ring(chat_id):
    ring = {str(epoch): storage.to_base64(key) for epoch, key in state.RINGS[chat_id].items()}
    storage.save_keys({storage.key_name(f"group_{chat_id}"): json.dumps(ring).encode()})


settled = {}  # chat ID -> what the group looked like once everything was done
asked_for_key = set()  # (chat ID, epoch) for keys that didn't work


def sync_group(chat_id, group):
    """Keeps up with a group's keys, and does its share of passing them on. Returns the chat's status."""
    _load_ring(chat_id)
    if group["state"] != "joined":
        return "invite" if group["state"] == "invited" else "joining"
    if chat_id not in state.KEYS:
        return "nokey"
    try:
        _update_group(chat_id, group)
    except HTTPError as error:
        if error.code != 409:  # 409 means another member got there first
            raise
    except (InvalidTag, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"Couldn't update group {chat_id}: {error!r}")
    if chat_id not in state.KEYS:
        return "nokey"
    return "ready" if encryption.ready(chat_id) else "joining"


def _lose_membership(chat_id):
    """You left and joined again on another device, so what's saved here is out of date."""
    state.KEYS.pop(chat_id)
    state.RINGS[chat_id].clear()
    storage.archive([storage.key_name(chat_id), storage.key_name(f"group_{chat_id}")])


def _take_history(chat_id, entries):
    """Saves a newer history, if it really continues the one this device has."""
    with storage.history_file() as db:
        row = db.execute("SELECT entries FROM logs WHERE chat = ?", (storage.history_name(chat_id),)).fetchone()
        known = json.loads(row[0]) if row else []
        if entries[:len(known)] != known:
            raise ValueError("The server sent a different history for this group")
        state.LOGS[chat_id] = log = group_history.replay(chat_id, entries)
        db.execute("INSERT OR REPLACE INTO logs VALUES (?, ?)", (storage.history_name(chat_id), json.dumps(entries)))
    return log


def _update_group(chat_id, group):
    ring, log = state.RINGS[chat_id], state.LOGS.get(chat_id)
    looks = (group["epoch"], group["log"], group["owner"], tuple((person["id"], person["state"]) for person in group["people"]))
    if settled.get(chat_id) == looks and not group["rekey"] and encryption.ready(chat_id):
        return  # nothing to do
    details = network.api(f"/groups/{chat_id}")
    secret, my_key = state.KEYS[chat_id], public_key(state.KEYS[chat_id])
    if my_public_key(details) != my_key:
        _lose_membership(chat_id)
        return
    entries = list(details["log"])

    def sign(path, kind, body, **entry):
        """Signs something, tells the server and adds it here."""
        text = log.write(state.MY_ID, secret, kind, **entry)
        group_history.replay(chat_id, entries).add(text)  # never send one that wouldn't be allowed
        network.api(path, {**body, "entry": text})
        entries.append(text)
        return _take_history(chat_id, entries)

    if not entries and not log:  # it's new
        log = group_history.History(chat_id)
        log = sign(f"/groups/{chat_id}/log", "create", {"kind": "create"}, **group_history.fingerprints(my_key))
    log = _take_history(chat_id, entries)
    if log.members.get(state.MY_ID) != group_history.fingerprints(my_key):
        raise ValueError("You aren't in this group's history")

    private_key = _member_key(secret)
    for epoch, commitment in enumerate(log.epochs, 1):
        if epoch not in ring or group_history.commitment(ring[epoch]) != commitment:
            ring.pop(epoch, None)
            try:
                ring[epoch] = _unwrap(epoch, details["keys"][epoch - 1], private_key, chat_id, commitment)
                _save_ring(chat_id)
            except (InvalidTag, ValueError, IndexError, TypeError) as error:
                print(f"Key {epoch} of group {chat_id} doesn't work: {error!r}")
                if epoch == len(log.epochs) and (chat_id, epoch) not in asked_for_key:
                    asked_for_key.add((chat_id, epoch))  # whoever made it got it wrong, so someone should make another
                    network.api(f"/groups/{chat_id}/rekey", method="POST")
                    details["rekey"] = True

    people = {person["id"]: person for person in details["people"]}
    joined = {who for who, person in people.items() if person["state"] == "joined"}
    if log.owner not in joined and group["owner"] == state.MY_ID:  # the owner's account is gone, and you're next
        log = sign(f"/groups/{chat_id}/log", "claim", {"kind": "claim"})
    if log.owner == state.MY_ID:  # the same for anyone else, or they turned down their invite
        for who in [who for who in (*log.members, *log.invited) if who not in people]:
            log = sign(f"/groups/{chat_id}/log", "remove", {"kind": "remove", "person_id": who}, who=who)

    if joined - set(log.members):
        raise ValueError("The server says someone is in the group who was never let in")
    if log.stale or details["rekey"]:  # the group is new or someone left
        epoch, key = len(log.epochs) + 1, os.urandom(32)
        keys = {}
        for who in joined:
            theirs = base64.b64decode(people[who]["public_key"])
            if group_history.fingerprints(theirs) != log.members[who]:
                raise ValueError("The server changed someone's key")
            keys[who] = _wrap(key, epoch, theirs, chat_id, who)
        ring[epoch] = key
        try:
            log = sign(f"/groups/{chat_id}/keys", "epoch", {"epoch": epoch, "keys": keys},
                       epoch=epoch, commitment=group_history.commitment(key))
        except OSError:
            del ring[epoch]  # someone else made one first
            raise
        _save_ring(chat_id)

    if len(log.epochs) == len(ring):
        for who in [who for who, person in people.items() if person["state"] == "joining" and who in log.invited]:
            try:
                theirs = base64.b64decode(people[who]["public_key"])
                theirs_says = group_history.fingerprints(theirs)
                keys = [_wrap(ring[epoch], epoch, theirs, chat_id, who) for epoch in sorted(ring)]
            except (ValueError, TypeError):  # their key is broken, which shouldn't keep others out
                continue
            log = sign(f"/groups/{chat_id}/people/{who}/welcome", "add",
                       {"public_key": people[who]["public_key"], "keys": keys}, who=who, **theirs_says)
    # Covers how it started, everyone's public keys and every group key, so changing any of them changes the number
    state.GROUP_NUMBERS[chat_id] = looks, safety._safety_digits(b"group-safety-number:" + log.summary())
    if looks[1] == len(log.heads):
        settled[chat_id] = looks


def create_group(name, sync_key=True):
    """sync_key is as in invite(). Returns (the new group's chat ID, None), or (None, a message to show)."""
    secret = os.urandom(32)
    try:
        chat_id = network.api("/groups", {"public_key": storage.to_base64(
            public_key(secret)), "sync_key": sync_key})["chat_id"]
    except OSError as error:
        return None, network.error_text(error)
    if not storage.is_uuid(chat_id) or chat_id in state.KEYS or chats.has_key(chat_id):
        return None, "The server sent something unexpected"
    if not sync_key:
        vault.keep_off(chat_id, True)
    storage.save_keys({storage.key_name(chat_id): secret})
    chats.sync()  # makes its first key
    try:
        _set_group_name(chat_id, name)  # which the name needs
    except (OSError, ValueError):
        return None, "The group was created, but its name couldn't be saved"
    chats.sync()
    return chat_id, None


def accept_group(chat_id):
    secret = os.urandom(32)
    storage.archive([storage.key_name(chat_id), storage.key_name(f"group_{chat_id}")])
    # Saved first, because once the server has the public key this is the only way in
    storage.save_keys({storage.key_name(chat_id): secret, storage.key_name(f"group_{chat_id}"): None})
    state.KEYS.pop(chat_id, None)
    state.RINGS.pop(chat_id, None)
    try:
        network.api(f"/groups/{chat_id}/accept", {"public_key": storage.to_base64(public_key(secret))})
    except OSError as error:
        return network.error_text(error)
    return chats.sync()


def add_to_group(chat, username):
    """Returns None, or a message to show."""
    chat_id, log = state.CHAT_IDS[chat], state.LOGS.get(state.CHAT_IDS[chat])
    if log is None or chat_id not in state.KEYS:
        return "People can't be added to this group from here"
    try:
        who = network.api(f"/groups/{chat_id}/people", {"username": username})["id"]
        entry = log.write(state.MY_ID, state.KEYS[chat_id], "invite", who=who)
        network.api(f"/groups/{chat_id}/people", {"username": username, "person_id": who, "entry": entry})
    except OSError as error:
        chats.sync()  # in case the history changed
        return network.error_text(error)
    except (KeyError, TypeError):
        return "The server sent something unexpected"
    chats.sync()
    return None


def goodbye(chat_id, user_id):
    """Signs that someone left or was removed, or None if this device can't."""
    log = state.LOGS.get(chat_id)
    if chat_id not in state.KEYS or log is None or state.MY_ID not in log.members or user_id not in (*log.members, *log.invited):
        return None
    return log.write(state.MY_ID, state.KEYS[chat_id], "remove", who=user_id)


def _remove(chat_id, user_id):
    network.api(f"/groups/{chat_id}/people/{user_id}/remove", {"entry": goodbye(chat_id, user_id)})


def remove_from_group(chat, user_id):
    """Returns None, or a message to show."""
    try:
        _remove(state.CHAT_IDS[chat], user_id)
    except OSError as error:
        chats.sync()
        return network.error_text(error)
    chats.sync()  # gives the group a new key right away
    return None


def leave_group(chat):
    """Leaves a group, or declines an invite to one. Returns None, or a message to show."""
    chat_id = state.CHAT_IDS[chat]
    try:
        try:
            _remove(chat_id, state.MY_ID)
        except HTTPError as error:
            if error.code != 409:
                raise
            chats.sync()  # the history changed in the meantime
            _remove(chat_id, state.MY_ID)
    except OSError as error:
        if not (isinstance(error, HTTPError) and error.code == 404):  # 404 means you're already out
            return network.error_text(error)
    chats.forget_chats([chat_id])
    chats.sync()
    return None
