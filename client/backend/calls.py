"""Starting and joining calls. The sound itself is in media/voice.py."""
import base64
import json
import os
import time

from cryptography.exceptions import InvalidTag

from . import encryption, network, state, storage


# Calls use the chat's own key, or the group's newest one. That key came from an ML-KEM exchange, so calls
# are safe from quantum computers too. voice.py makes everyone a sending key of their own from it.
def start_call(chat):
    """Returns (the call, None), or (None, a message to show)."""
    chat_id, call_id = state.CHAT_IDS[chat], os.urandom(16).hex()
    # Shows everyone else that someone with the key started this call, and when. For groups it also says
    # which of the group's keys the call uses
    try:
        ticket = storage.to_base64(encryption.seal(json.dumps({"started": time.time()}).encode(), chat_id, f":call:{call_id}"))
        network.api(f"/chats/{chat_id}/call", {"call_id": call_id, "ticket": ticket})
    except ValueError:
        return None, "Couldn't encrypt that. Try again in a moment."
    except OSError as error:
        return None, network.error_text(error)
    return {"id": call_id, "caller": state.MY_ID, "ticket": ticket, "people": []}, None


def call_secret(chat_id, call):
    """The key a call uses, or None if nobody in the chat really started it."""
    try:
        if not encryption.ready(chat_id):
            return None
        data = base64.b64decode(call["ticket"])
        started = storage.parse_json(encryption.unseal(state.KEYS[chat_id], data, chat_id, call["caller"], f":call:{call['id']}"))["started"]
        # Not an old one that the server kept
        if type(started) not in (int, float) or not -600 < time.time() - started < 86400:
            return None
        if chat_id not in state.RINGS:
            return state.KEYS[chat_id]
        epoch = len(state.LOGS[chat_id].epochs)  # only the newest, which nobody who left has
        return state.RINGS[chat_id][epoch] if data[:4] == epoch.to_bytes(4, "big") else None
    except (ValueError, KeyError, TypeError, InvalidTag):
        return None


def send_call_line(chat_id, kind):
    """Adds a line about a call to its chat, as an ordinary encrypted message. Safe to run in a thread."""
    try:
        # The same length as a short message, so the server can't tell which it is
        network.api(f"/chats/{chat_id}/messages", {"ciphertext": storage.to_base64(encryption.seal(encryption.pack({"text": kind}), chat_id, encryption.CALL_LINE))}, timeout=3)
    except (OSError, KeyError, ValueError) as error:
        print(f"Couldn't add a line about the call: {error!r}")


def decline_call(call_id):
    """Also cancels a call you started, if nobody has answered. Safe to run in a thread."""
    try:
        network.api(f"/calls/{call_id}", method="DELETE")
    except OSError:
        pass  # it already ended
