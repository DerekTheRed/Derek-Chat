import asyncio
import base64
import importlib.util
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Header, Depends, WebSocket
from pydantic import BaseModel, Field

from models.accounts import init_user_table, get_user_by_id, get_user_by_username, check_login, create_user, update_login, set_last_active, get_last_active, delete_user
from models.chats import (init_chat_tables, get_user_chats, get_chat_members, create_dm,
                          get_key_exchange, accept_invite, delete_key_ciphertext,
                          delete_invite, get_receipts, save_receipt, delete_chat, get_deleted_chats,
                          get_reaction_counts)
from models.groups import (init_group_tables, create_group, get_group, get_people, get_group_invites,
                           get_group_keys, invite_person, accept_group, set_new_key, welcome, remove_person,
                           set_group_title, set_group_picture, get_group_picture, get_group_picture_version)
from models.vault import init_vault_tables, get_vault_state, get_vault, create_vault, save_vault_key, forget_vault_key, allow_vault_key
from models.blocks import init_block_table, set_blocked, get_blocked, has_blocked
from models.calls import CALLS, MAX_SHARES, MAX_SPEAKERS, start_call, call_entry, decline, join, share_screen, watch_screen
from models import live
from models.avatars import init_avatar_table, make_avatar, set_avatar, get_avatar, get_avatar_version, delete_avatar
from models.messages import init_message_table, post_message, get_messages, change_message, post_image, get_image, delete_old_files, allow_shrinking, shrink, set_reactions, get_reactions
from models.privacy import init_privacy_tables, get_privacy, set_privacy, get_private_read, save_private_read, delete_private_reads, delete_privacy
from models.tokens import init_token_table, get_server_id, create_session, get_token_user, get_sessions, end_session, end_token, reset_token, delete_token

# The biggest file people can send, in megabytes. Apps pick up a change within a few seconds of a restart
MAX_FILE_MB = 50
# The longest message people can send, in characters. Most emojis count as two or more
MAX_MESSAGE_LENGTH = 512
# How many days the server keeps photos and files before deleting them. 0 = forever
FILE_DAYS = 30
# The most people a group can have, counting invites. All of them can be in a call at once
MAX_GROUP_MEMBERS = 256
# The most data someone's shared screen or camera can use, in megabits per second. More looks better while a
# lot is moving, but the server sends this much to every viewer
STREAM_MEGABITS = 12
# The most pictures per second in a stream. Apps send fewer if their computer or connection can't keep up
STREAM_FPS = 60

# The server can't read messages, so it can only check their encrypted size. This leaves room for
# characters that take 3 bytes, plus up to 64 bytes that encrypting and replying add
MAX_MESSAGE_TEXT = (MAX_MESSAGE_LENGTH * 3 + 64 + 2) // 3 * 4

# Calls need one of these, which "pip install websockets" gives you
CAN_CALL = any(map(importlib.util.find_spec, ("websockets", "wsproto")))

MAX_FILE_BYTES = int(MAX_FILE_MB * 1_048_576)
# Encrypting adds up to 32 bytes, then base64 makes everything a third bigger
MAX_FILE_TEXT = (MAX_FILE_BYTES + 32 + 2) // 3 * 4

async def clean_up():
    """Every hour, deletes old files and gives unused space back to the disk."""
    while True:
        try:
            deleted = await asyncio.to_thread(delete_old_files, FILE_DAYS)
            if deleted:
                print(f"Deleted {deleted} files older than {FILE_DAYS} days")
            await asyncio.to_thread(shrink)
        except sqlite3.Error as error:
            print(f"Couldn't clean up, trying again in an hour: {error}")
        await asyncio.sleep(3600)

class NoCallLogs(logging.Filter):
    """Keeps calls, and when people have the app open, out of what the server prints."""

    def filter(self, record):
        text = record.getMessage()
        return "/call" not in text and "/live" not in text and text not in ("connection open", "connection closed")

@asynccontextmanager
async def lifespan(app: FastAPI):
    for name in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(name).addFilter(NoCallLogs())
    live.start()
    init_user_table()
    init_chat_tables()
    init_message_table()
    init_group_tables()
    init_vault_tables()
    init_block_table()
    init_token_table()
    init_avatar_table()
    init_privacy_tables()
    allow_shrinking()
    if not CAN_CALL:
        print('Calls are off. To turn them on, run "pip install websockets" and restart the server')
    cleaning = asyncio.create_task(clean_up())
    yield
    cleaning.cancel()

app = FastAPI(lifespan=lifespan)

class Message(BaseModel):
    # base64, the server never sees the text
    ciphertext: str = Field(max_length=MAX_MESSAGE_TEXT)

class Photo(BaseModel):
    """A photo or any other file. The server isn't told which, or its name."""
    ciphertext: str = Field(max_length=8100)  # its details and fingerprint, encrypted
    image: str = Field(max_length=MAX_FILE_TEXT)  # base64, encrypted by the app

class Reactions(BaseModel):
    ciphertext: str | None = Field(max_length=1000)  # encrypted emojis, or null to remove them

class Login(BaseModel):
    username: str
    password_hash: str  # hashed by the app, the server never sees the password
    device: str = Field(default="Unknown device", max_length=100)  # shown in your list of devices

class Signup(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_]{1,20}$")
    password_hash: str

class NewUsername(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_]{1,20}$")
    password_hash: str  # current password, hashed with the current username
    new_password_hash: str  # same password, hashed with the new username

class NewPassword(BaseModel):
    password_hash: str
    new_password_hash: str

class Read(BaseModel):
    count: int  # how many of the chat's messages have been on screen
    reactions: int = 0  # the newest reaction's number that has been on screen

class Invite(BaseModel):
    username: str
    public_key: str  # base64 ML-KEM-768 public key
    sync_key: bool = True  # False if the server shouldn't keep their copy of the chat's key

class NewCall(BaseModel):
    call_id: str = Field(pattern="^[0-9a-f]{32}$")  # chosen by the app, so it can be part of the encryption
    ticket: str = Field(max_length=500)  # base64, encrypted with the chat's key, so other apps know it's real

class Accept(BaseModel):
    key_ciphertext: str  # base64 ML-KEM-768 ciphertext

class Vault(BaseModel):
    proof: str = Field(max_length=200)  # base64, encrypted with the account key

class VaultKey(BaseModel):
    data: str = Field(max_length=200)  # base64, a chat's key encrypted with the account key
    vault_id: str  # which account key that was

class GroupName(BaseModel):
    ciphertext: str = Field(max_length=1000)

class NewGroup(BaseModel):
    public_key: str  # base64 ML-KEM-768 public key
    sync_key: bool = True  # as in Invite

class GroupInvite(BaseModel):
    username: str

class GroupAccept(BaseModel):
    public_key: str

class NewKey(BaseModel):
    epoch: int
    keys: dict[int, str]  # user ID -> the key, encrypted for them

class Welcome(BaseModel):
    public_key: str  # what the keys were encrypted for
    keys: list[str]

class Avatar(BaseModel):
    image: str = Field(max_length=400_000)  # base64 PNG

class Privacy(BaseModel):
    # Leave one out to keep it as it is
    read_receipts: bool | None = None
    show_online: bool | None = None
    allow_invites: bool | None = None

class DeleteAccount(BaseModel):
    password_hash: str

class ChatIds(BaseModel):
    ids: list[int] = Field(max_length=10_000)

def bearer_token(authorization: str = Header(default="")):
    return authorization.removeprefix("Bearer ")

def current_user(token: str = Depends(bearer_token)):
    user_id = get_token_user(token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user_id

def require_member(chat_id, user_id):
    if user_id not in get_chat_members(chat_id):
        raise HTTPException(status_code=403, detail="Not your chat")

def people_in(chat_id):
    """Everyone in a chat, and anyone who's been invited to it."""
    return {*get_chat_members(chat_id), *(person[0] for person in get_people(chat_id))}

def changed(chat_id):
    """Tells everyone in a chat that there's something new."""
    live.tell(people_in(chat_id))

def changed_person(user_id):
    """Tells everyone who has a chat with someone."""
    live.tell({user_id}.union(*(people_in(chat_id) for chat_id, _ in get_user_chats(user_id))))

def require_unblocked(user_id, other_id):
    """Stops people from reaching each other if either has blocked the other."""
    name = get_user_by_id(other_id)[1]
    if has_blocked(other_id, user_id):
        raise HTTPException(status_code=403, detail=f"{name} has blocked you")
    if has_blocked(user_id, other_id):
        raise HTTPException(status_code=403, detail=f"You've blocked {name}. Unblock them first")

def require_invitable(user_id, other_id):
    require_unblocked(user_id, other_id)
    if not get_privacy(other_id)["allow_invites"]:
        raise HTTPException(status_code=403, detail=f"{get_user_by_id(other_id)[1]} isn't accepting invites")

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
        raise HTTPException(status_code=409, detail="The group's key just changed. Try again")

def wrapped_key(text):
    data = base64.b64decode(text)
    if not 1100 < len(data) < 1300:
        raise HTTPException(status_code=400, detail="Bad key data")
    return data

def require_password(user_id, password_hash):
    if check_login(get_user_by_id(user_id)[1], password_hash) != user_id:
        raise HTTPException(status_code=403, detail="Wrong password")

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

@app.get("/")
def home():
    return {"status": "Server is running!", "server_id": get_server_id()}

@app.post("/login")
def login(details: Login):
    user_id = check_login(details.username, details.password_hash)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Wrong username or password")
    return {"user_id": user_id, "token": create_session(user_id, details.device)}

@app.post("/signup", status_code=201)
def signup(details: Signup):
    try:
        return {"user_id": create_user(details.username, details.password_hash)}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="That username is taken")

@app.post("/token/reset")
def new_token(user_id: int = Depends(current_user), token: str = Depends(bearer_token)):
    return {"token": reset_token(user_id, token)}  # logs out every other device

@app.post("/logout")
def logout(user_id: int = Depends(current_user), token: str = Depends(bearer_token)):
    end_token(token)
    return {"ok": True}

@app.get("/me/devices")
def devices(user_id: int = Depends(current_user), token: str = Depends(bearer_token)):
    return [{"id": session_id, "name": name, "created_at": created, "last_used": used, "current": bool(current)}
            for session_id, name, created, used, current in get_sessions(user_id, token)]

@app.delete("/me/devices/{device_id}")
def log_out_device(device_id: int, user_id: int = Depends(current_user)):
    if not end_session(user_id, device_id):
        raise HTTPException(status_code=404, detail="That device is already logged out")
    return {"ok": True}

def receipt_status(chat_id, user_id, others, messages):
    """Marks this chat's messages as delivered to you, then says how far your own newest one got."""
    delivered, read = get_receipts(chat_id)
    if len(messages) > delivered.get(user_id, 0):
        save_receipt(chat_id, "delivered_to", user_id, len(messages))
        if len(others) == 1 and any(message[1] != user_id for message in messages[delivered.get(user_id, 0):]):
            live.tell(others)  # it was theirs, so now it says "Delivered" there
    # A message's position in the chat, counting from 1
    newest = max((n for n, message in enumerate(messages, 1) if message[1] == user_id and not message[5] and not message[7]), default=0)
    if not newest or not others:
        return None
    # If you've turned read receipts off, you don't get other people's either
    can_see_read = get_privacy(user_id)["read_receipts"]
    if can_see_read and all(read.get(other, 0) >= newest for other in others):
        status = "read"
    elif all(delivered.get(other, 0) >= newest for other in others):
        status = "delivered"
    else:
        status = "sent"
    return {"message": newest, "status": status}

def unread_count(chat_id, user_id, messages):
    """Messages from other people that you haven't had on screen yet."""
    read = max(get_receipts(chat_id)[1].get(user_id, 0), get_private_read(chat_id, user_id))
    return sum(message[1] != user_id and not message[5] for message in messages[read:])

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
    return {"owner": group["owner"], "epoch": group["epoch"], "rekey": bool(group["rekey"]),
            "state": state, "people": people,
            "title": to_text(group["title"]) if state == "joined" else None, "title_by": group["title_by"],
            "picture": get_group_picture_version(chat_id) if state == "joined" else None}

@app.get("/me")
def me(user_id: int = Depends(current_user)):
    chats = []
    for chat_id, created_at in get_user_chats(user_id):
        others = [m for m in get_chat_members(chat_id) if m != user_id]
        group = get_group(chat_id)
        names = [group["name"]] if group else [get_user_by_id(m)[1] for m in others]
        invited_by, public_key, key_ciphertext = get_key_exchange(chat_id)
        messages = get_messages(chat_id)
        reactions = [r for found in get_reactions(chat_id).values() for r in found]
        reaction_count, reactions_seen = get_reaction_counts(chat_id)
        # Reactions count as activity, like messages do. Ones from before that was added have no time
        last_message_at = max([message[3] for message in messages if not message[5]]
                              + [when for *_, when in reactions if when], default=None)
        new_reactions = sum(who != user_id and number > reactions_seen.get(user_id, 0)
                            for who, _, number, _ in reactions)
        chats.append({"id": chat_id, "name": ", ".join(names), "members": others,
                      "created_at": created_at, "last_message_at": last_message_at,
                      "receipt": receipt_status(chat_id, user_id, others, messages),
                      # Goes up with every edit, delete or reaction, so apps know to load the chat again
                      "changes": sum(message[4] for message in messages) + reaction_count,
                      "unread": unread_count(chat_id, user_id, messages) + new_reactions,
                      # Only once you've both agreed to chat, so an invite can't be used to watch someone
                      "last_active": visible_last_active(user_id, others[0]) if others and public_key is None and not group else None,
                      "group": group and group_entry(chat_id, group, "joined"),
                      "invited_by": invited_by, "public_key": to_text(public_key),
                      "key_ciphertext": to_text(key_ciphertext),
                      "call": call_entry(chat_id, user_id),
                      "avatar": get_avatar_version(others[0]) if others and not group else None})
    for chat_id, state in get_group_invites(user_id):  # nothing about the messages until they're in
        group = get_group(chat_id)
        chats.append({"id": chat_id, "name": "", "members": [], "created_at": group["created_at"],
                      "last_message_at": None, "receipt": None, "changes": 0, "unread": 0, "last_active": None,
                      "group": group_entry(chat_id, group, state), "invited_by": None, "public_key": None,
                      "key_ciphertext": None, "avatar": None})
    return {"user_id": user_id, "username": get_user_by_id(user_id)[1],
            "avatar": get_avatar_version(user_id), "privacy": get_privacy(user_id), "vault": get_vault_state(user_id),
            "max_message_length": MAX_MESSAGE_LENGTH, "max_file_bytes": MAX_FILE_BYTES, "file_days": FILE_DAYS,
            "limits": {"group_members": MAX_GROUP_MEMBERS, "stream_megabits": STREAM_MEGABITS, "stream_fps": STREAM_FPS,
                       "streams": MAX_SHARES, "speakers": MAX_SPEAKERS},
            "calls": CAN_CALL, "live": CAN_CALL, "blocked": [{"id": other, "name": get_user_by_id(other)[1]} for other in get_blocked(user_id)], "chats": chats}

@app.put("/me/username")
def change_username(details: NewUsername, user_id: int = Depends(current_user)):
    require_password(user_id, details.password_hash)
    try:
        update_login(user_id, details.username, details.new_password_hash)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="That username is taken")
    changed_person(user_id)
    return {"ok": True}

@app.put("/me/password")
def change_password(details: NewPassword, user_id: int = Depends(current_user),
                    token: str = Depends(bearer_token)):
    require_password(user_id, details.password_hash)
    update_login(user_id, get_user_by_id(user_id)[1], details.new_password_hash)
    return {"token": reset_token(user_id, token)}  # signs out every other device

@app.post("/me/delete")
def delete_account(details: DeleteAccount, user_id: int = Depends(current_user)):
    require_password(user_id, details.password_hash)
    people = {user_id}.union(*(people_in(chat_id) for chat_id, _ in get_user_chats(user_id)))
    chat_ids = delete_user(user_id)
    delete_token(user_id)  # signs out every device
    delete_private_reads(chat_ids)
    delete_privacy(user_id)
    delete_avatar(user_id)
    live.tell(people)
    return {"ok": True}

@app.put("/me/blocked/{other_id}")
def block(other_id: int, user_id: int = Depends(current_user)):
    if other_id == user_id or get_user_by_id(other_id) is None:
        raise HTTPException(status_code=404, detail="That user can't be blocked")
    set_blocked(user_id, other_id, True)
    live.tell([user_id, other_id])
    return {"ok": True}

@app.delete("/me/blocked/{other_id}")
def unblock(other_id: int, user_id: int = Depends(current_user)):
    set_blocked(user_id, other_id, False)
    live.tell([user_id, other_id])
    return {"ok": True}

@app.put("/me/privacy")
def change_privacy(details: Privacy, user_id: int = Depends(current_user)):
    set_privacy(user_id, details.read_receipts, details.show_online, details.allow_invites)
    changed_person(user_id)
    return get_privacy(user_id)

@app.put("/me/avatar")
def upload_avatar(details: Avatar, user_id: int = Depends(current_user)):
    try:
        image = make_avatar(base64.b64decode(details.image, validate=True))
    except ValueError:
        raise HTTPException(status_code=400, detail="That picture can't be used")
    set_avatar(user_id, image)
    changed_person(user_id)
    return {"ok": True}

@app.get("/users/{other_id}/avatar")
def read_avatar(other_id: int, user_id: int = Depends(current_user)):
    # Only you and people you have a chat or invite with can see your picture
    if other_id != user_id and not any(other_id in get_chat_members(chat_id)
                                       for chat_id, _ in get_user_chats(user_id)):
        raise HTTPException(status_code=403, detail="Not your contact")
    image = get_avatar(other_id)
    if image is None:
        raise HTTPException(status_code=404, detail="No picture")
    return {"image": to_text(image)}

@app.post("/heartbeat")
def heartbeat(user_id: int = Depends(current_user)):
    if get_privacy(user_id)["show_online"]:  # while hidden, it isn't even recorded
        set_last_active(user_id)
    return {"ok": True}

@app.post("/invites", status_code=201)
def invite(details: Invite, user_id: int = Depends(current_user)):
    other = get_user_by_username(details.username)
    if other is None:
        raise HTTPException(status_code=404, detail="No user with that name")
    if other[0] == user_id:
        raise HTTPException(status_code=400, detail="You can't invite yourself")
    require_invitable(user_id, other[0])
    chat_id = create_dm(user_id, other[0], user_id, from_text(details.public_key, 1184))
    if chat_id is None:
        raise HTTPException(status_code=409, detail="You already have a chat or invite with them")
    if not details.sync_key:
        forget_vault_key(user_id, chat_id)
    changed(chat_id)
    return {"chat_id": chat_id}

@app.post("/chats/{chat_id}/accept")
def accept(chat_id: int, details: Accept, user_id: int = Depends(current_user)):
    require_can_send(chat_id, user_id)
    if not accept_invite(chat_id, user_id, from_text(details.key_ciphertext, 1088)):
        raise HTTPException(status_code=409, detail="There's no invite to accept")
    changed(chat_id)
    return {"ok": True}

@app.delete("/chats/{chat_id}")
def remove_chat(chat_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)  # either person can delete it, for both
    if get_group(chat_id):
        require_group(chat_id, user_id, owner=True)
    people = people_in(chat_id)
    delete_chat(chat_id)
    live.tell(people)
    delete_private_reads([chat_id])
    return {"ok": True}

@app.post("/chats/deleted")
def deleted_chats(details: ChatIds, user_id: int = Depends(current_user)):
    """Lets an app find out which of its saved keys are for chats that are gone."""
    return {"ids": get_deleted_chats(details.ids)}

@app.delete("/invites/{chat_id}")
def remove_invite(chat_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)  # either person can end a pending invite
    people = people_in(chat_id)
    if not delete_invite(chat_id):
        raise HTTPException(status_code=409, detail="That invite was already accepted")
    live.tell(people)
    return {"ok": True}

@app.delete("/chats/{chat_id}/key-ciphertext")
def key_received(chat_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    delete_key_ciphertext(chat_id, user_id)
    changed(chat_id)
    return {"ok": True}

@app.get("/chats/{chat_id}/messages")
def read(chat_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    reactions = get_reactions(chat_id)
    messages = get_messages(chat_id)
    names = {sender: get_user_by_id(sender)[1] for sender in {message[1] for message in messages}}

    def describe(event):
        kind, _, target = event.partition(":")  # whoever was removed might not be a sender
        target = target and get_user_by_id(int(target))
        return {"kind": kind, "target": target[1] if target else None}

    return [{"id": message_id, "sender_name": names[sender], "sender_id": sender, "ciphertext": base64.b64encode(data).decode(),
             "created_at": created, "edited": changes > 0 and not deleted, "deleted": bool(deleted),
             "image": image is not None, "expired": image == 0, "event": describe(event) if event else None,
             "reactions": [{"user_id": who, "ciphertext": to_text(emojis), "number": number, "created_at": when}
                           for who, emojis, number, when in reactions.get(message_id, [])]}
            for message_id, sender, data, created, changes, deleted, image, event in messages]

@app.post("/chats/{chat_id}/read")
def mark_read(chat_id: int, details: Read, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    count = max(0, min(details.count, len(get_messages(chat_id))))  # can't read ahead
    save_receipt(chat_id, "delivered_to", user_id, count)
    # Only used for your own unread count. Nobody else is told
    save_receipt(chat_id, "reactions_seen", user_id,
                 max(0, min(details.reactions, get_reaction_counts(chat_id)[0])))
    if get_privacy(user_id)["read_receipts"]:
        save_receipt(chat_id, "read_by", user_id, count)
        if not get_group(chat_id):  # in a big group this would be constant
            changed(chat_id)
    else:  # clears your unread badge without telling anyone
        save_private_read(chat_id, user_id, count)
    live.tell([user_id])
    return {"ok": True}

@app.post("/chats/{chat_id}/messages")
def send(chat_id: int, message: Message, user_id: int = Depends(current_user)):
    require_can_send(chat_id, user_id)
    data = base64.b64decode(message.ciphertext)
    require_current_key(chat_id, data)
    message_id = post_message(chat_id, user_id, data)
    changed(chat_id)
    return {"id": message_id}

@app.put("/chats/{chat_id}/messages/{message_id}")
def edit(chat_id: int, message_id: int, message: Message, user_id: int = Depends(current_user)):
    require_can_send(chat_id, user_id)
    data = base64.b64decode(message.ciphertext)
    require_current_key(chat_id, data)
    if not change_message(chat_id, message_id, user_id, data):
        raise HTTPException(status_code=404, detail="That message can't be edited")
    changed(chat_id)
    return {"ok": True}

@app.delete("/chats/{chat_id}/messages/{message_id}")
def delete(chat_id: int, message_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    if not change_message(chat_id, message_id, user_id, None):
        raise HTTPException(status_code=404, detail="That message can't be deleted")
    changed(chat_id)
    return {"ok": True}

@app.post("/chats/{chat_id}/images")
def send_image(chat_id: int, photo: Photo, user_id: int = Depends(current_user)):
    require_can_send(chat_id, user_id)
    details, image = base64.b64decode(photo.ciphertext), base64.b64decode(photo.image)
    require_current_key(chat_id, details, image)
    message_id = post_image(chat_id, user_id, details, image)
    changed(chat_id)
    return {"id": message_id}

@app.get("/chats/{chat_id}/images/{message_id}")
def read_image(chat_id: int, message_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    image = get_image(chat_id, message_id)
    if not image:
        raise HTTPException(status_code=404, detail="That was deleted or has expired")
    return {"image": to_text(image)}

@app.put("/chats/{chat_id}/messages/{message_id}/reactions")
def react(chat_id: int, message_id: int, reactions: Reactions, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    data = None if reactions.ciphertext is None else base64.b64decode(reactions.ciphertext)
    if data is not None:  # taking one back is always fine
        require_can_send(chat_id, user_id)
        require_current_key(chat_id, data)
    if not set_reactions(chat_id, message_id, user_id, data):
        raise HTTPException(status_code=404, detail="That message was deleted")
    changed(chat_id)
    return {"ok": True}

def require_callable(chat_id, user_id):
    """Returns the ID of the person who'd be called, or None in a group."""
    require_member(chat_id, user_id)
    if get_group(chat_id):
        return None
    others = [member for member in get_chat_members(chat_id) if member != user_id]
    if len(others) != 1:
        raise HTTPException(status_code=400, detail="There's nobody to call")
    if get_key_exchange(chat_id)[1] is not None:
        raise HTTPException(status_code=409, detail="They haven't accepted your invite yet")
    require_unblocked(user_id, others[0])
    return others[0]

def may_call(token, user_id, chat_id):
    members = get_chat_members(chat_id)
    if get_token_user(token) != user_id or user_id not in members:
        return False
    return get_group(chat_id) is not None or not any(
        has_blocked(user_id, other) or has_blocked(other, user_id) for other in members)

# These are async so that everything about calls happens in one thread
@app.post("/chats/{chat_id}/call", status_code=201)
async def call(chat_id: int, details: NewCall, user_id: int = Depends(current_user)):
    if not CAN_CALL:
        raise HTTPException(status_code=501, detail="This server doesn't support calls")
    other_id = await asyncio.to_thread(require_callable, chat_id, user_id)
    problem = start_call(details.call_id, chat_id, user_id, other_id, details.ticket, may_call, changed)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    return {"ok": True}

@app.delete("/calls/{call_id}")
async def decline_call(call_id: str, user_id: int = Depends(current_user)):
    call = CALLS.get(call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="That call already ended")
    await asyncio.to_thread(require_member, call.chat_id, user_id)
    await decline(call, user_id)
    return {"ok": True}

@app.websocket("/live")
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
    await live.watch(socket, user_id, lambda: get_token_user(token) == user_id)

@app.websocket("/calls/{call_id}")
async def call_sound(socket: WebSocket, call_id: str):
    await socket.accept()
    try:  # the first message says who it is
        hello = json.loads(await asyncio.wait_for(socket.receive_text(), 10))
        token, session, opus = hello["token"], hello["session"], hello.get("opus") is True
        if not isinstance(token, str) or len(base64.b64decode(session, validate=True)) != 16:
            raise ValueError
    except Exception:  # they left, or it isn't the app
        try:
            await socket.close()
        except RuntimeError:
            pass
        return
    call, user_id = CALLS.get(call_id), await asyncio.to_thread(get_token_user, token)
    if call and not await asyncio.to_thread(may_call, token, user_id, call.chat_id):
        call = None
    await join(socket, call, user_id, token, session, opus)

@app.websocket("/calls/{call_id}/screen")
async def call_screen(socket: WebSocket, call_id: str):
    """For sharing a screen or camera, or watching someone's."""
    await socket.accept()
    try:  # the first message says who it is, and which of the two
        hello = json.loads(await asyncio.wait_for(socket.receive_text(), 10))
        token, session, sharer = hello["token"], hello.get("session"), hello.get("watch")
        video = hello.get("video", 0)
        if not isinstance(token, str) or video not in (0, 1, 2) or not (isinstance(sharer, int) or len(base64.b64decode(session, validate=True)) == 16):
            raise ValueError
    except Exception:  # they left, or it isn't the app
        try:
            await socket.close()
        except RuntimeError:
            pass
        return
    call, user_id = CALLS.get(call_id), await asyncio.to_thread(get_token_user, token)
    if sharer is None:
        await share_screen(socket, call, user_id, session)
    else:
        await watch_screen(socket, call, user_id, sharer, video)

@app.post("/groups", status_code=201)
def new_group(details: NewGroup, user_id: int = Depends(current_user)):
    chat_id = create_group(user_id, from_text(details.public_key, 1184))
    if not details.sync_key:
        forget_vault_key(user_id, chat_id)
    return {"chat_id": chat_id}

@app.put("/groups/{chat_id}/name")
def name_group(chat_id: int, details: GroupName, user_id: int = Depends(current_user)):
    # Anyone can encrypt the name of a group from before names were encrypted
    group = require_group(chat_id, user_id)
    require_group(chat_id, user_id, owner=group["title"] is not None)
    data = base64.b64decode(details.ciphertext)
    require_current_key(chat_id, data)
    set_group_title(chat_id, user_id, data)
    changed(chat_id)
    return {"ok": True}

@app.get("/groups/{chat_id}")
def group_details(chat_id: int, user_id: int = Depends(current_user)):
    group = require_group(chat_id, user_id)
    return {"epoch": group["epoch"], "rekey": bool(group["rekey"]),
            "keys": [to_text(data) for data in get_group_keys(chat_id, user_id)],
            "people": [{"id": person, "state": state, "public_key": to_text(public_key)}
                       for person, _, state, public_key in get_people(chat_id)]}

@app.post("/groups/{chat_id}/people", status_code=201)
def add_to_group(chat_id: int, details: GroupInvite, user_id: int = Depends(current_user)):
    require_group(chat_id, user_id, owner=True)
    other = get_user_by_username(details.username)
    if other is None:
        raise HTTPException(status_code=404, detail="No user with that name")
    if other[0] != user_id:
        require_invitable(user_id, other[0])
    problem = invite_person(chat_id, other[0], MAX_GROUP_MEMBERS)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    changed(chat_id)
    return {"ok": True}

@app.delete("/groups/{chat_id}/people/{person_id}")
def remove_from_group(chat_id: int, person_id: int, user_id: int = Depends(current_user)):
    if person_id != user_id:  # anyone can take themselves out, even from an invite
        require_group(chat_id, user_id, owner=True)
    people = people_in(chat_id)
    if get_group(chat_id) is None or not remove_person(
            chat_id, person_id, None if person_id == user_id else user_id):
        raise HTTPException(status_code=404, detail="They're not in this group")
    live.tell(people)
    return {"ok": True}

@app.post("/groups/{chat_id}/accept")
def join_group(chat_id: int, details: GroupAccept, user_id: int = Depends(current_user)):
    if not accept_group(chat_id, user_id, from_text(details.public_key, 1184)):
        raise HTTPException(status_code=409, detail="There's no invite to accept")
    changed(chat_id)
    return {"ok": True}

@app.post("/groups/{chat_id}/keys")
def new_group_key(chat_id: int, details: NewKey, user_id: int = Depends(current_user)):
    require_group(chat_id, user_id)
    if not set_new_key(chat_id, details.epoch, {person: wrapped_key(key) for person, key in details.keys.items()}):
        raise HTTPException(status_code=409, detail="The group just changed. Try again")
    changed(chat_id)
    return {"ok": True}

@app.post("/groups/{chat_id}/people/{person_id}/welcome")
def let_in(chat_id: int, person_id: int, details: Welcome, user_id: int = Depends(current_user)):
    require_group(chat_id, user_id)
    if not welcome(chat_id, person_id, from_text(details.public_key, 1184), [wrapped_key(k) for k in details.keys]):
        raise HTTPException(status_code=409, detail="The group just changed. Try again")
    # They can read the old messages, but those shouldn't all show up as unread
    count = len(get_messages(chat_id))
    save_receipt(chat_id, "delivered_to", person_id, count)
    save_receipt(chat_id, "reactions_seen", person_id, get_reaction_counts(chat_id)[0])
    if get_privacy(person_id)["read_receipts"]:
        save_receipt(chat_id, "read_by", person_id, count)
    else:
        save_private_read(chat_id, person_id, count)
    changed(chat_id)
    return {"ok": True}

@app.put("/groups/{chat_id}/picture")
def change_group_picture(chat_id: int, details: Avatar, user_id: int = Depends(current_user)):
    require_group(chat_id, user_id)  # anyone in it can
    data = base64.b64decode(details.image)
    require_current_key(chat_id, data)
    set_group_picture(chat_id, user_id, data)
    changed(chat_id)
    return {"ok": True}

@app.get("/groups/{chat_id}/picture")
def read_group_picture(chat_id: int, user_id: int = Depends(current_user)):
    require_group(chat_id, user_id)
    picture = get_group_picture(chat_id)
    if picture is None:
        raise HTTPException(status_code=404, detail="No photo")
    version, chosen_by, image = picture
    return {"version": version, "user_id": chosen_by, "image": to_text(image)}

@app.get("/me/vault")
def read_vault(user_id: int = Depends(current_user)):
    vault = get_vault(user_id)
    if vault is None:
        raise HTTPException(status_code=404, detail="There's no account key yet")
    proof, keys = vault
    return {"proof": to_text(proof), "keys": {str(chat_id): to_text(data) for chat_id, data in keys.items()}}

@app.post("/me/vault", status_code=201)
def new_vault(details: Vault, user_id: int = Depends(current_user)):
    if not create_vault(user_id, base64.b64decode(details.proof)):
        raise HTTPException(status_code=409, detail="This account already has an account key")
    live.tell([user_id])
    return {"ok": True}

@app.put("/me/vault")
def replace_vault(details: Vault, user_id: int = Depends(current_user)):
    create_vault(user_id, base64.b64decode(details.proof), replace=True)
    live.tell([user_id])
    return {"ok": True}

@app.put("/me/vault/{chat_id}")
def add_to_vault(chat_id: int, details: VaultKey, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    version = save_vault_key(user_id, chat_id, base64.b64decode(details.data), details.vault_id)
    if version is None:
        raise HTTPException(status_code=409, detail="Your account key or this chat's settings were changed on another device")
    live.tell([user_id])
    return {"version": version}

@app.delete("/me/vault/{chat_id}")
def remove_from_vault(chat_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    forget_vault_key(user_id, chat_id)
    live.tell([user_id])
    return {"ok": True}

# The key itself comes later, from whichever device has it
@app.post("/me/vault/{chat_id}")
def allow_in_vault(chat_id: int, user_id: int = Depends(current_user)):
    require_member(chat_id, user_id)
    allow_vault_key(user_id, chat_id)
    live.tell([user_id])
    return {"ok": True}
