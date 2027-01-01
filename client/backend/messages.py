"""Reading, sending, editing and deleting messages."""
import base64
import math
import re
import sqlite3
import time
from datetime import datetime
from urllib.error import HTTPError

from cryptography.exceptions import InvalidTag

from . import attachments, chats, encryption, network, reactions, state, storage, times

RELOAD_SECONDS = 60  # how long messages are kept before loading all of them again, in case of things like new names
LATE_SECONDS = 900  # if a message says it was sent longer than this before or after the server got it, that's shown


def read_message(key, message, chat_id):
    """Opens any kind of message. Returns a dictionary with its "kind" (TEXT, CALL_LINE or IMAGE_INFO), "id", "edits"
    and "at", and what was in it. Raises an error if it can't be opened."""
    data, sender = base64.b64decode(message["ciphertext"]), message["sender_id"]
    for kind in (encryption.IMAGE_INFO,) if message.get("image") else (encryption.TEXT, encryption.CALL_LINE):
        try:
            details = storage.parse_json(encryption.unseal(key, data, chat_id, sender, kind))
            break
        except InvalidTag:
            pass
    else:
        raise InvalidTag
    reply_to = details.get("reply_to")
    if not (isinstance(details["id"], str) and re.fullmatch("[0-9a-f]{32}", details["id"]) and type(details["edits"]) is int
            and 0 <= details["edits"] < 2 ** 53 and type(details["at"]) is int and 0 <= details["at"] < 2 ** 35
            and (reply_to is None or storage.is_number(reply_to)) and (kind == encryption.IMAGE_INFO or isinstance(details["text"], str))):
        raise ValueError("Bad message")
    return {**details, "kind": kind}


class _Checker:
    """Goes through a chat's messages in order, and notices if the server repeated, swapped or left out any."""

    def __init__(self, chat_id):
        self.chat_id, self.name = chat_id, storage.history_name(chat_id)
        with storage.history_file() as db:
            self.known = {message: (inner, edits, deleted) for message, inner, edits, deleted in db.execute(
                "SELECT message, inner, revision, deleted FROM seen WHERE chat = ?", (self.name,))}
        self.places = {inner: message for message, (inner, *_) in self.known.items()}
        self.listed, self.new, self.epoch = set(), {}, 0

    def problem(self, message, found):
        """Why a message can't be trusted, or None. found is what read_message() returned."""
        message_id, inner, edits = message["id"], found["id"], found["edits"]
        known = self.known.get(message_id)
        if self.places.get(inner, message_id) != message_id:
            return "an older message was repeated"
        if known:
            if known[2]:
                return "a deleted message was brought back"
            if edits < known[1] or inner != known[0]:
                return "an older message was put in its place"
        if not edits:  # an edited one is newer than its place in the chat
            epoch = int.from_bytes(base64.b64decode(message["ciphertext"])[:4], "big") if self.chat_id in state.LOGS else 0
            if epoch < self.epoch:
                return "it was encrypted with a key that's no longer used"
            self.epoch = epoch
        self.places[inner] = message_id
        if not known or known[:2] != (inner, edits):
            self.new[message_id] = inner, edits, 0
        return None

    def deleted(self, message_id):
        known = self.known.get(message_id)
        if known and not known[2]:
            self.new[message_id] = known[0], known[1], 1

    def finish(self):
        state.HIDDEN[self.chat_id] = sum(message not in self.listed and not deleted for message, (*_, deleted) in self.known.items())
        state.MESSAGE_IDS[self.chat_id] = {message: entry[:2] for message, entry in {**self.known, **self.new}.items()}
        if self.new:
            with storage.history_file() as db:
                db.executemany("INSERT OR REPLACE INTO seen VALUES (?, ?, ?, ?, ?)",
                               [(self.name, message, *entry) for message, entry in self.new.items()])


def fits(key, message, chat_id):
    try:
        read_message(key, message, chat_id)
        return True
    except (ValueError, KeyError, TypeError, InvalidTag):
        return False


def _load(chat, chat_id):
    """Gets a chat's messages from the server, but only the ones that aren't here yet if nothing else changed. Returns
    (them, what was in the ones that were opened before, what get_messages() made of them if that's still right)."""
    path, now = f"/chats/{chat_id}/messages", time.monotonic()
    count, changes = state.COUNTS.get(chat), state.CHANGES.get(chat)
    # A new key can open messages that were locked before
    keys = state.KEYS.get(chat_id), tuple(state.RINGS.get(chat_id, ())), chat_id in state.LOGS
    last = state.LOADED.pop(chat_id, None)  # put back at the end, so nothing stays if this fails
    if last and count is not None and last["changes"] == changes and now - last["at"] < RELOAD_SECONDS:
        listed = last["listed"]
        if count > len(listed):
            listed = listed + network.api(f"{path}?after={listed[-1]['id'] if listed else 0}")
        if count <= len(listed):
            same = last["messages"] if listed is last["listed"] and last["keys"] == keys else None
            state.LOADED[chat_id] = {**last, "listed": listed, "keys": keys, "messages": same}
            return listed, last["opened"], same
    listed, opened = network.api(path), last["opened"] if last else {}
    if not isinstance(listed, list):
        raise ValueError("Bad messages")
    here = {m["ciphertext"] for m in listed}
    opened = {name: found for name, found in opened.items() if name[0] in here}
    state.LOADED[chat_id] = {"at": now, "changes": changes, "listed": listed, "opened": opened, "keys": keys, "messages": None}
    return listed, opened, None


def get_messages(chat):
    """Return the chat's messages, or None if the server can't be reached.
    Deleted ones are included but empty, because receipts count messages by position."""
    chat_id = state.CHAT_IDS[chat]
    if state.STATUS[chat] == "old":
        return []
    try:
        listed, opened, messages = _load(chat, chat_id)
        if messages is None:
            checker, messages = _Checker(chat_id), []
            for m in listed:
                if not storage.is_number(m["id"]) or m["id"] in checker.listed or not storage.is_uuid(m["sender_id"]):
                    raise ValueError("Bad message")
                checker.listed.add(m["id"])
                messages.append(_show_message(m, chat, chat_id, checker, opened))
            checker.finish()
            state.LOADED[chat_id]["messages"] = messages
        return list(messages)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(f"Couldn't load messages: {error!r}")
        return None


def _show_message(m, chat, chat_id, checker, opened):
    """One message, ready for the window. opened has what was in the ones from before, so they aren't opened again. Anything wrong with it only affects this one."""
    found = image = file = problem = None
    event = m["event"] if isinstance(m.get("event"), dict) and "kind" in m["event"] else None
    deleted = bool(m.get("deleted"))
    time_label = times.clock(m["created_at"])
    if deleted:
        checker.deleted(m["id"])
    elif event and event["kind"] in CALL_LINES:
        event, problem = None, "it wasn't really from anyone"  # lines about calls are encrypted
    elif not event:
        try:
            name = m["ciphertext"], m["sender_id"], bool(m.get("image"))
            if name not in opened:
                opened[name] = read_message(state.KEYS[chat_id], m, chat_id)
            found = opened[name]
            problem = checker.problem(m, found)
            if problem is None and found["kind"] == encryption.IMAGE_INFO:
                image, file = attachments.attachment(found, m)
            if problem is None and abs(found["at"] - times.to_local(m["created_at"]).timestamp()) > LATE_SECONDS:
                sent = datetime.fromtimestamp(found["at"]).astimezone()
                time_label += f" · sent {sent:%b} {sent.day}, {sent:%H:%M}"
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, OSError, InvalidTag):
            found = None
    if problem or not found:
        text = f"Blocked: {problem}" if problem else None
    elif found["kind"] == encryption.CALL_LINE:
        text = None
        if found["text"] in CALL_LINES:
            event = {"kind": found["text"], "target": None}
    else:
        text = "Photo" if image else file["name"] if file else found.get("text")  # the first is for the sidebar
    if event:
        text = _event_text(m, event)
    locked = not deleted and (text is None or bool(problem))
    if deleted or text is None:
        text = "" if deleted else "Encrypted message that this device can't open"
    plain = not (event or deleted or locked)
    return {"id": m["id"], "locked": locked, "sender_id": m["sender_id"], "mine": m["sender_id"] == state.MY_ID, "text": text,
            # Only groups need to say who it's from
            "sender": chats.clean_name(m.get("sender_name")) if chat in state.GROUPS and m["sender_id"] != state.MY_ID and not event else None,
            "event": bool(event),
            # Not worth a notification
            "quiet": bool(event) and event["kind"] in CALL_LINES - {"call"},
            "image": image, "file": file, "reply_to": found.get("reply_to") if plain else None,
            "reactions": reactions.read_reactions(m, chat_id) if plain else [], "reacted": reactions.read_reaction_times(m, chat_id) if plain else [],
            "at": m["created_at"], "edited": not event and bool(m.get("edited") or found and found["edits"]),
            "deleted": deleted, "time": time_label}


def encrypt(text, chat_id, reply_to=None, before=None):
    return storage.to_base64(encryption.seal(encryption.pack({"text": text, "reply_to": reply_to}, before), chat_id))


def send_message(message, chat, reply_to=None):
    """Sends a message. Returns None, or a message to show."""
    chat_id = state.CHAT_IDS[chat]
    if not encryption.ready(chat_id):
        return "This device doesn't have this chat's key"
    try:
        try:
            network.api(f"/chats/{chat_id}/messages", {"ciphertext": encrypt(message, chat_id, reply_to)})
        except HTTPError as error:
            if error.code != 409 or chat not in state.GROUPS:
                raise
            chats.sync()  # someone just left the group, so get or make its new key and try once more
            network.api(f"/chats/{chat_id}/messages", {"ciphertext": encrypt(message, chat_id, reply_to)})
    except OSError as error:
        return network.error_text(error)
    except ValueError:
        return "Couldn't encrypt that. Try again in a moment."
    return None


def edit_message(message_id, text, chat, reply_to=None):
    """Replaces one of your messages. If it was a reply, pass reply_to so it stays one. Returns None, or a message to show."""
    chat_id = state.CHAT_IDS[chat]
    if not encryption.ready(chat_id):
        return "This device doesn't have this chat's key"
    if chat_id in state.LOADED:
        state.LOADED[chat_id]["at"] = -math.inf  # so it's loaded again
    get_messages(chat)  # the newest version has to be known, because this one says that it comes after it
    inner, edits = state.MESSAGE_IDS.get(chat_id, {}).get(message_id, (None, 0))
    try:
        network.api(f"/chats/{chat_id}/messages/{message_id}", {
            "ciphertext": encrypt(text, chat_id, reply_to, (inner, edits))}, method="PUT")
    except ValueError:
        return "Couldn't encrypt that. Try again in a moment."
    except OSError as error:
        return network.error_text(error)
    return None


def delete_message(message_id, chat):
    """Erases one of your messages for everyone. Returns None, or a message to show."""
    try:
        network.api(f"/chats/{state.CHAT_IDS[chat]}/messages/{message_id}", method="DELETE")
    except OSError as error:
        return network.error_text(error)
    return None


CALL_LINES = {"call", "call_ended", "call_missed", "call_declined"}


def _event_text(message, event):
    """What happened, for the lines in a chat that aren't from anyone."""
    who = "You" if message["sender_id"] == state.MY_ID else chats.clean_name(message.get("sender_name") or "Someone")
    target = "you" if event.get("target") == state.USERNAME else chats.clean_name(event.get("target") or "someone")
    return {"joined": f"{who} joined the group", "left": f"{who} left the group",
            "removed": f"{who} removed {target}", "picture": f"{who} changed the group photo",
            "call": f"{who} started a call", "call_ended": "The call ended",
            "call_missed": "The call wasn't answered", "call_declined": "The call was declined"}.get(str(event["kind"]), "Something changed")
