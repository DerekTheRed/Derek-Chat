"""What apps check to stay up to date."""
import asyncio
import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, WebSocket

from config import (
    CAN_CALL, FILE_DAYS, MAX_FILE_BYTES, MAX_GROUP_MEMBERS, MAX_MESSAGE_LENGTH, MAX_NOTICE_LENGTH,
    NOTICE_FILE, STREAM_FPS, STREAM_MEGABITS, VERSION,
)
from database import reading
from dependencies import current_user, to_text
from models.accounts import get_last_active, get_username, set_last_active
from models.avatars import get_avatar_version
from models.blocks import get_blocked, has_blocked
from models.chats import get_chat, get_chat_members, get_progress, get_reaction_count, get_user_chats, save_progress
from models.groups import get_group, get_group_invites, get_group_picture_version, get_log_length, get_people
from models.messages import summarize, summarize_reactions
from models.privacy import get_privacy
from models.sessions import get_token_user
from models.vault import get_vault_state
from services import live, push
from services.calls import call_entry, MAX_SHARES, MAX_SPEAKERS
from services.limits import allow

router = APIRouter()


def get_notice():
    """What's in the notice file, or None if there's nothing."""
    try:
        with NOTICE_FILE.open(encoding="utf-8-sig", errors="replace") as file:
            text = file.read(MAX_NOTICE_LENGTH).strip()
        changed_at = NOTICE_FILE.stat().st_mtime
    except OSError:  # there isn't one
        return None
    if not text:
        return None
    return {"id": hashlib.sha256(text.encode()).hexdigest()[:16],  # a new one when the text changes, so apps know it's unread
            "text": text, "updated_at": datetime.fromtimestamp(changed_at, timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")}


def receipt_status(user_id, others, newest, progress):
    """How far your own newest message got. newest is its position in the chat, counting from 1."""
    if not newest or not others:
        return None
    # If you've turned read receipts off, you don't get other people's either
    if get_privacy(user_id)["read_receipts"] and all(progress[other]["read"] >= newest for other in others):
        status = "read"
    elif all(progress[other]["delivered"] >= newest for other in others):
        status = "delivered"
    else:
        status = "sent"
    return {"message": newest, "status": status}


def visible_last_active(user_id, other_id):
    """When they were last active, or None if either of you hides your online status or blocked the other."""
    if has_blocked(user_id, other_id) or has_blocked(other_id, user_id):
        return None
    if get_privacy(user_id)["show_online"] and get_privacy(other_id)["show_online"]:
        return get_last_active(other_id)
    return None


def group_entry(chat_id, group, state):
    people = [{"id": person, "name": name, "state": status,
               # Pictures are only for people who are in the group
               "avatar": get_avatar_version(person) if state == status == "joined" else None} for person, name, status, _ in get_people(chat_id)
              if state == "joined" or person == group["owner"]]  # invites only say who the owner is
    return {"log": get_log_length(chat_id) if state == "joined" else 0,
            "owner": group["owner"], "epoch": group["epoch"], "rekey": bool(group["rekey"]),
            "state": state, "people": people,
            "title": to_text(group["title"]) if state == "joined" else None, "title_by": group["title_by"],
            "picture": get_group_picture_version(chat_id) if state == "joined" else None}


def chat_entry(chat_id, user_id):
    """What /me says about a chat you're in."""
    version, created_at, invited_by, public_key, key_ciphertext = get_chat(chat_id)
    progress, group = get_progress(chat_id), get_group(chat_id)
    others, mine = [member for member in progress if member != user_id], progress[user_id]
    other = others[0] if others and not group else None
    count, changes, last_message, unread, theirs, newest = summarize(
        chat_id, user_id, mine["delivered"], max(mine["read"], mine["private_read"]))
    last_reaction, new_reactions = summarize_reactions(chat_id, user_id, mine["reactions_seen"])
    if count > mine["delivered"]:  # you've got all of them now
        save_progress(chat_id, user_id, delivered=count)
        if len(others) == 1 and theirs:
            live.tell(others)  # so now it says "Delivered" there
    return {"id": chat_id, "version": version, "name": get_username(other) if other else "", "members": others,
            "created_at": created_at,
            # Reactions count as activity, like messages do
            "last_message_at": max(filter(None, (last_message, last_reaction)), default=None),
            "receipt": receipt_status(user_id, others, newest, progress),
            # The second goes up with every edit, delete or reaction. If neither did, apps don't load the chat again
            "messages": count, "changes": changes + get_reaction_count(chat_id),
            "unread": unread + new_reactions,
            # Only once you've both agreed to chat, so an invite can't be used to watch someone
            "last_active": visible_last_active(user_id, other) if other and public_key is None else None,
            "group": group and group_entry(chat_id, group, "joined"),
            "invited_by": invited_by, "public_key": to_text(public_key), "key_ciphertext": to_text(key_ciphertext),
            "call": call_entry(chat_id, user_id), "avatar": get_avatar_version(other) if other else None}


def invite_entry(chat_id, state):
    """The same for a group you aren't in yet. It has nothing about the messages."""
    group = get_group(chat_id)
    return {"id": chat_id, "version": get_chat(chat_id)[0], "name": "", "members": [], "created_at": group["created_at"],
            "last_message_at": None, "receipt": None, "changes": 0, "unread": 0, "last_active": None,
            "group": group_entry(chat_id, group, state), "invited_by": None, "public_key": None,
            "key_ciphertext": None, "call": None, "avatar": None}


@router.get("/me")
def me(user_id: str = Depends(current_user)):
    with reading():  # so all of this uses one connection
        return {"user_id": user_id, "username": get_username(user_id), "version": VERSION,
                "avatar": get_avatar_version(user_id), "privacy": get_privacy(user_id), "vault": get_vault_state(user_id),
                "max_message_length": MAX_MESSAGE_LENGTH, "max_file_bytes": MAX_FILE_BYTES, "file_days": FILE_DAYS,
                "limits": {"group_members": MAX_GROUP_MEMBERS, "stream_megabits": STREAM_MEGABITS, "stream_fps": STREAM_FPS,
                           "streams": MAX_SHARES, "speakers": MAX_SPEAKERS},
                "calls": CAN_CALL, "live": CAN_CALL, "notice": get_notice(),
                "push": push.available(),
                "blocked": [{"id": other, "name": name} for other, name in get_blocked(user_id)],
                "chats": [*(chat_entry(chat_id, user_id) for chat_id in get_user_chats(user_id)),
                          *(invite_entry(chat_id, state) for chat_id, state in get_group_invites(user_id))]}


@router.post("/heartbeat")
def heartbeat(user_id: str = Depends(current_user)):
    if get_privacy(user_id)["show_online"]:  # while hidden, it isn't even recorded
        set_last_active(user_id)
    return {"ok": True}


def heard_typing(user_id, text):
    """Someone's app said that they started or stopped typing. Passes it on to who may know, which are the same people
    who can see when they're online, and everyone else in a group."""
    if not allow("typing", user_id, 40, 20):
        return
    try:
        found = json.loads(text)
        chat_id, on = found["chat"], found["typing"]
    except (ValueError, KeyError, TypeError):
        return
    if not isinstance(chat_id, str) or not isinstance(on, bool):
        return
    with reading():
        members = get_chat_members(chat_id)
        if user_id not in members or not get_privacy(user_id)["show_online"] or get_chat(chat_id)[3] is not None:
            return  # the last one is an invite that hasn't been accepted
        group = get_group(chat_id)
        people = [other for other in members if other != user_id and get_privacy(other)["show_online"]
                  and (group or not (has_blocked(user_id, other) or has_blocked(other, user_id)))]
    live.tell_typing(people, chat_id, user_id, on)


@router.websocket("/live")
async def live_updates(socket: WebSocket):
    await socket.accept()
    try:  # the first message says who it is
        token = json.loads(await asyncio.wait_for(socket.receive_text(), 10))["token"]
        user_id = await asyncio.to_thread(get_token_user, token) if isinstance(token, str) else None
    except Exception:  # they left, or it isn't the app
        user_id = None
    if user_id is None:
        try:
            await socket.close()
        except RuntimeError:
            pass
        return
    await live.watch(socket, user_id, lambda: get_token_user(token) == user_id,
                     lambda text: heard_typing(user_id, text))
