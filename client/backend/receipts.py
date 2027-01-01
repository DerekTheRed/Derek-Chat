"""How far messages got, and how far you've read."""
import json

from . import network, state, storage


def read_receipts():
    try:
        return storage.read_file(storage.receipt_file)
    except (OSError, ValueError):
        return {}


def save_receipt(chat_id, receipt):
    stored = dict(read_receipts())
    if not (isinstance(receipt, dict) and type(receipt.get("message")) is int and receipt.get("status") in ("sent", "delivered", "read")):
        return
    if stored.get(storage.key_name(chat_id)) != receipt:
        stored[storage.key_name(chat_id)] = receipt
        storage.write_private(storage.receipt_file, json.dumps(stored, indent=2))


def receipt(chat, messages):
    """"Sent", "Delivered" or "Read" for your newest message, or None if there isn't one."""
    saved = read_receipts().get(storage.key_name(state.CHAT_IDS.get(chat)))
    mine = [n for n, message in enumerate(messages, 1)
            if message["mine"] and not message.get("deleted") and not message.get("event")]
    if not mine:
        return None
    if saved and saved["message"] == mine[-1]:
        return saved["status"].capitalize()
    return "Sent"  # nothing newer from the server yet


def mark_read(chat, count, reactions=0):
    """Tells the server you've seen the first `count` messages of this chat, and its
    reactions up to number `reactions`."""
    chat_id = state.CHAT_IDS[chat]
    sent = state.READ_SENT.get(chat_id, (0, 0))
    if count <= sent[0] and reactions <= sent[1]:
        return
    try:
        network.api(f"/chats/{chat_id}/read", {"count": count, "reactions": reactions})
        state.READ_SENT[chat_id] = (count, reactions)
        state.UNREAD[chat] = 0  # clears the badge without waiting for the next sync
    except OSError:
        pass  # tries again on the next refresh
