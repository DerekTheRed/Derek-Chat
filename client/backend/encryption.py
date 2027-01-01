"""Encrypting and opening everything that's in a chat."""
import json
import os
import secrets
import time
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import group_history, state

# What a piece of encrypted data is, so the server can't pass one kind off as another
TEXT, IMAGE, IMAGE_INFO, GROUP_PHOTO = "", ":image", ":image-info", ":group-photo"
GROUP_NAME = ":group-name"
CALL_LINE = ":call-line"  # a line in the chat about a call
SIGNED = b"derek-chat message:"  # so these signatures can't be used for anything else


def ready(chat_id):
    """True if this device can encrypt things for this chat."""
    if chat_id not in state.KEYS:
        return False
    if chat_id not in state.RINGS:
        return True
    log = state.LOGS.get(chat_id)
    return bool(log) and not log.stale and len(log.epochs) in state.RINGS[chat_id]


@lru_cache(maxsize=10_000)
def _message_key(key):
    """Messages have a key of their own, so they can't be mixed up with what else the chat's key is used for."""
    return HKDF(SHA256(), 32, salt=None, info=b"derek-chat messages").derive(key)


def seal(data, chat_id, kind=TEXT):
    nonce = os.urandom(12)  # must be new every time
    context = f"{chat_id}:{state.MY_ID}{kind}".encode()  # ties it to this chat and sender
    if chat_id in state.RINGS:  # groups use their newest key, and say which one it is
        if not ready(chat_id):
            raise ValueError("The group needs a new key first")
        epoch = len(state.LOGS[chat_id].epochs)
        context += f":{epoch}".encode()
        # Everyone in a group has its key, so a signature is what shows who it's from
        signature = group_history.signing_key(state.KEYS[chat_id]).sign(SIGNED + context + b"\0" + data)
        return epoch.to_bytes(4, "big") + nonce + AESGCM(_message_key(state.RINGS[chat_id][epoch])).encrypt(nonce, signature + data, context)
    return nonce + AESGCM(_message_key(state.KEYS[chat_id])).encrypt(nonce, data, context)


def unseal(key, data, chat_id, sender_id, kind=TEXT):
    """Raises InvalidTag if it isn't really from them."""
    context = f"{chat_id}:{sender_id}{kind}".encode()
    if chat_id not in state.RINGS:
        return AESGCM(_message_key(key)).decrypt(data[:12], data[12:], context)
    epoch = int.from_bytes(data[:4], "big")
    context += f":{epoch}".encode()
    opened = AESGCM(_message_key(state.RINGS[chat_id][epoch])).decrypt(data[4:16], data[16:], context)
    signature, opened = opened[:64], opened[64:]
    if not state.LOGS[chat_id].signed(sender_id, epoch, SIGNED + context + b"\0" + opened, signature):
        raise InvalidTag
    return opened


def pack(details, before=None):
    """What's inside a message. Its ID and time are in there too, so the server can't repeat it or say it's from
    another day. before is (ID, edits) if this replaces one. The size is rounded up, so it says less."""
    inner, edits = before or (None, -1)
    data = json.dumps({"id": inner or secrets.token_hex(16), "edits": edits + 1, "at": round(time.time()), **details},
                      ensure_ascii=False, separators=(",", ":")).encode()
    return data.ljust(2 ** max(8, (len(data) - 1).bit_length()))
