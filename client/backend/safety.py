"""Checking that nobody is in between you and the people you talk to."""
import hashlib
import json

from . import state, storage


def verification(chat):
    """"verified" if you've compared this chat's safety number, "changed" if it isn't the one you compared or they have
    another name now, or None."""
    number, saved = safety_number(chat), storage.saved_text(_verified_name(chat))
    if not saved:
        return None
    try:
        verified = json.loads(saved)
    except ValueError:
        return None
    return "verified" if number and verified == {"number": number, "name": _verified_as(chat)} else "changed"


def _verified_as(chat):
    return None if chat in state.GROUPS else chat


def _verified_name(chat):
    # Kept for the person rather than the chat, so you'll also know if a new chat with them isn't really with them
    people = state.MEMBERS.get(chat)
    return storage.key_name(f"verified_user_{people[0]}" if people and chat not in state.GROUPS else f"verified_chat_{state.CHAT_IDS.get(chat)}")


def set_verified(chat, on):
    number = safety_number(chat)
    if number or not on:
        storage.save_keys({_verified_name(chat): json.dumps({"number": number, "name": _verified_as(chat)}).encode() if on else None})


def warning(chat):
    """Something you should know about this chat, or ""."""
    if verification(chat) == "changed":
        return "Safety number changed. See chat info."
    hidden = state.HIDDEN.get(state.CHAT_IDS.get(chat), 0)
    return f"The server is hiding {hidden} message{'' if hidden == 1 else 's'}" if hidden else ""


def safety_number(chat):
    """A fingerprint of the chat's key, or None if there's no key yet.
    Both people see the same number only if they hold the same key, so nobody sits between them."""
    if chat in state.GROUPS:
        return state.GROUP_NUMBERS.get(state.CHAT_IDS[chat], (None, None))[1]
    key = state.KEYS.get(state.CHAT_IDS.get(chat))
    if key is None:
        return None
    return _safety_digits(b"chat-safety-number:" + key)


def _safety_digits(data):
    # 40 digits is about 132 bits. Don't shorten it: a short number can be forged by trying many keys
    digest = hashlib.sha256(data).digest()
    digits = f"{int.from_bytes(digest, 'big') % 10**40:040d}"
    groups = [digits[i:i + 5] for i in range(0, 40, 5)]
    return "\n".join(" ".join(groups[i:i + 4]) for i in (0, 4))
