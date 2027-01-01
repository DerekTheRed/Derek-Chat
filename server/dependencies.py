"""Checks and helpers that the routes share."""
import base64

from fastapi import Depends, Header, HTTPException

from config import PROTOCOL
from models.accounts import get_username
from models.blocks import has_blocked
from models.chats import get_chat_members, get_user_chats
from models.groups import get_group, get_people
from models.privacy import get_privacy
from models.sessions import get_token_user
from services import live, push


def bearer_token(authorization: str = Header(default="")):
    return authorization.removeprefix("Bearer ")


def require_new_app(x_chat_protocol: str = Header(default="1")):
    if x_chat_protocol != str(PROTOCOL):
        raise HTTPException(status_code=426, detail="This app is out of date. Update it to use this server.")


def current_user(token: str = Depends(bearer_token), _: None = Depends(require_new_app)):
    user_id = get_token_user(token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user_id


def require_member(chat_id, user_id):
    if user_id not in get_chat_members(chat_id):
        raise HTTPException(status_code=403, detail="Not your chat")


def is_contact(user_id, other_id):
    """Whether two people are in any chat together."""
    return any(other_id in get_chat_members(chat_id) for chat_id in get_user_chats(user_id))


def people_in(chat_id):
    """Everyone in a chat, and anyone who's been invited to it."""
    return {*get_chat_members(chat_id), *(person[0] for person in get_people(chat_id))}


def changed(chat_id, news_from=None):
    """Tells everyone in a chat that there's something new. If it's worth a notification, news_from is the person it's from,
    and everyone else's phones are woken up."""
    people = people_in(chat_id)
    live.tell(people)
    if news_from:
        push.notify(people - {news_from})


def changed_person(user_id):
    """Tells everyone who has a chat with someone."""
    live.tell({user_id}.union(*(people_in(chat_id) for chat_id in get_user_chats(user_id))))


def require_unblocked(user_id, other_id):
    """Stops people from reaching each other if either has blocked the other."""
    name = get_username(other_id)
    if has_blocked(other_id, user_id):
        raise HTTPException(status_code=403, detail=f"{name} has blocked you")
    if has_blocked(user_id, other_id):
        raise HTTPException(status_code=403, detail=f"You've blocked {name}. Unblock them first.")


def require_invitable(user_id, other_id):
    require_unblocked(user_id, other_id)
    if not get_privacy(other_id)["allow_invites"]:
        raise HTTPException(status_code=403, detail=f"{get_username(other_id)} isn't accepting invites")


def require_can_send(chat_id, user_id):
    """For anything the other person would see. Blocking doesn't affect groups."""
    require_member(chat_id, user_id)
    if get_group(chat_id) is None:
        for member in get_chat_members(chat_id):
            if member != user_id:
                require_unblocked(user_id, member)


def require_group(chat_id, user_id, owner=False):
    require_member(chat_id, user_id)
    group = get_group(chat_id)
    if group is None:
        raise HTTPException(status_code=404, detail="That isn't a group")
    if owner and group["owner"] != user_id:
        raise HTTPException(status_code=403, detail="Only the group's owner can do that")
    return group


def require_current_key(chat_id, *data):
    """In a group, refuses anything encrypted with a key that someone who left might have."""
    group = get_group(chat_id)
    if group and (group["rekey"] or any(int.from_bytes(d[:4], "big") != group["epoch"] for d in data)):
        raise HTTPException(status_code=409, detail="The group's key just changed. Try again.")


def decode(text):
    try:
        return base64.b64decode(text, validate=True)
    except ValueError:
        raise HTTPException(status_code=400, detail="Bad data")


def to_text(data):
    return base64.b64encode(data).decode() if data else None


def from_text(text, size):
    try:
        data = base64.b64decode(text, validate=True)
    except ValueError:
        data = b""
    if len(data) != size:
        raise HTTPException(status_code=400, detail="Bad key data")
    return data
