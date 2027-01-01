"""Reactions to messages."""
import base64
import json

from cryptography.exceptions import InvalidTag

from . import encryption, network, state, storage
from utils.emojis import is_emoji


def _reaction_kind(message_id):
    return f":reaction:{message_id}"  # so the server can't move reactions to another message


def read_reaction_times(message, chat_id):
    """Who reacted and when: a list of {"emoji", "mine", "number", "at"}."""
    found = []
    for reaction in message.get("reactions", []):
        if isinstance(reaction, dict) and isinstance(reaction.get("created_at"), str) and type(reaction.get("number")) is int:
            alone = read_reactions({**message, "reactions": [reaction]}, chat_id)
            if alone:
                found.append({"emoji": alone[0]["emoji"], "mine": alone[0]["mine"], "who": alone[0]["who"][0],
                              "number": reaction["number"], "at": reaction["created_at"]})
    return found


def reaction_events(messages):
    """Every reaction as (when, number, mine, text), in order. The text is for previews."""
    return sorted((r["at"], r["number"], r["mine"],
                   f"{'You reacted' if r['mine'] else r['who'] + ' reacted' if r['who'] else 'Reacted'} {r['emoji']} to “{message['text']}”")
                  for message in messages if not message["deleted"] for r in message["reacted"])


def read_reactions(message, chat_id):
    """A list of {"emoji", "count", "mine"}, oldest first."""
    found = {}
    for reaction in message.get("reactions", []):
        try:
            sender = reaction["user_id"]
            emojis = storage.parse_json(encryption.unseal(state.KEYS[chat_id], base64.b64decode(reaction["ciphertext"]),
                                        chat_id, sender, _reaction_kind(message["id"])))
        except (KeyError, ValueError, TypeError, InvalidTag):
            continue
        if not isinstance(emojis, list):
            continue
        # One each, whatever their app sent. Anything that isn't an emoji is ignored
        for emoji in [e for e in emojis if is_emoji(e)][-1:]:
            entry = found.setdefault(emoji, {"emoji": emoji, "count": 0, "mine": False, "who": []})
            entry["count"] += 1
            entry["who"].append("You" if sender == state.MY_ID else state.NAMES.get(sender, "Someone")
                                if chat_id in state.RINGS else None)
            entry["mine"] = entry["mine"] or sender == state.MY_ID
    return list(found.values())


def react(message_id, emoji, chat):
    """Sets your one reaction to a message, or removes it if emoji is None.
    Returns None, or a message to show."""
    chat_id = state.CHAT_IDS[chat]
    if not encryption.ready(chat_id):
        return "This device doesn't have this chat's key"
    ciphertext = None
    if emoji:
        # Padded to one size, or the length would hint at which emoji it is
        data = json.dumps([emoji], ensure_ascii=False).encode().ljust(512)
        try:
            ciphertext = storage.to_base64(encryption.seal(data, chat_id, _reaction_kind(message_id)))
        except ValueError:
            return "Couldn't encrypt that. Try again in a moment."
    try:
        network.api(f"/chats/{chat_id}/messages/{message_id}/reactions", {"ciphertext": ciphertext}, method="PUT")
    except OSError as error:
        return network.error_text(error)
    return None
