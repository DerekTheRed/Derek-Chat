"""Who's typing. It goes through the connection that LiveUpdates keeps open, and nothing about it is saved."""
import json
from time import monotonic

from . import state, storage

SHOWN = 6  # seconds until someone stops being shown as typing, unless their app says it again
AGAIN = 3  # how often your own app says it
_said = None, 0  # (the chat you were last said to be typing in, when)


def heard_typing(text):
    """Takes in what the server said. Returns False if it was about something else."""
    try:
        found = storage.parse_json(text)
        chat_id, person, on = found["chat"], found["user"], found["typing"]
    except (ValueError, KeyError, TypeError):
        return False
    if chat_id not in state.CHAT_IDS.values() or not storage.is_uuid(person):
        return True
    if on is True:  # "after" is kept, and filled in by typing_messages()
        state.TYPING.setdefault((chat_id, person), {"after": ...})["until"] = monotonic() + SHOWN
    else:
        state.TYPING.pop((chat_id, person), None)
    return True


def typing_messages(chat, messages):
    """A message that says "..." for everyone who's typing, to show under the chat's real ones."""
    now, chat_id = monotonic(), state.CHAT_IDS.get(chat)
    if chat in state.GROUPS:
        names = {p["id"]: p["name"] for p in state.GROUPS[chat]["people"] if p["state"] == "joined"}
    else:
        names = dict.fromkeys(state.MEMBERS.get(chat, ()))
    found = []
    for (place, person), entry in list(state.TYPING.items()):
        if place == chat_id:
            newest = next((m["id"] for m in reversed(messages) if m["sender_id"] == person), None)
            if entry["after"] is ...:
                entry["after"] = newest
            elif entry["after"] != newest:  # this is what they were typing
                entry["until"] = 0
        if entry["until"] <= now:
            del state.TYPING[place, person]
        elif place == chat_id and person in names and person != state.MY_ID:
            found.append({"id": f"typing {person}", "typing": True, "locked": True, "sender_id": person, "mine": False,
                          "text": "...", "sender": names[person], "event": False, "quiet": True, "image": None, "file": None,
                          "reply_to": None, "reactions": [], "reacted": [], "at": "", "edited": False, "deleted": False,
                          "time": "\u00a0"})  # blank, so it's as tall as other messages
    return found


def typing_news(chat_id):
    """What to tell the server now that you're typing in this chat, or in none if it's None. Hiding your online status
    hides this too."""
    global _said
    (before, when), now, news = _said, monotonic(), []
    if not state.PRIVACY["show_online"]:
        chat_id = None
    if before not in (None, chat_id):
        news.append(json.dumps({"chat": before, "typing": False}))
    if chat_id and (chat_id != before or now - when >= AGAIN):
        news.append(json.dumps({"chat": chat_id, "typing": True}))
    if news or chat_id is None:
        _said = chat_id, now
    return news
