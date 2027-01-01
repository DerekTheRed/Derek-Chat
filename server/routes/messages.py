"""Messages, files and reactions."""
import base64

from fastapi import APIRouter, Depends, HTTPException, Request

from config import MAX_USER_MB
from dependencies import changed, current_user, decode, require_can_send, require_current_key, require_member, to_text
from models.accounts import get_username
from models.chats import get_reaction_count, save_progress
from models.groups import get_group
from models.messages import (
    change_message, count_messages, get_image, get_messages, get_reactions, post_message, set_reaction, stored_bytes,
)
from models.privacy import get_privacy
from schemas import Id, Message, Photo, Reactions, Read
from services import live
from services.limits import limit

router = APIRouter()


@router.get("/chats/{chat_id}/messages")
def read(chat_id: Id, request: Request, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    reactions = get_reactions(chat_id)
    after = request.query_params.get("after", "0")  # apps that have the rest only ask for new ones
    messages = get_messages(chat_id, int(after) if after.isdecimal() else 0)
    names = {sender: get_username(sender) for sender in {message[1] for message in messages}}

    def describe(event):
        kind, _, target = event.partition(":")  # whoever was removed might not be a sender
        return {"kind": kind, "target": get_username(target) if target else None}

    return [{"id": message_id, "sender_name": names[sender], "sender_id": sender, "ciphertext": base64.b64encode(data).decode(),
             "created_at": created, "edited": changes > 0 and not deleted, "deleted": bool(deleted),
             "image": image is not None, "expired": image == 0, "event": describe(event) if event else None,
             "reactions": [{"user_id": who, "ciphertext": to_text(emojis), "number": number, "created_at": when}
                           for who, emojis, number, when in reactions.get(message_id, [])]}
            for message_id, sender, data, created, changes, deleted, image, event in messages]


@router.post("/chats/{chat_id}/read")
def mark_read(chat_id: Id, details: Read, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    count = max(0, min(details.count, count_messages(chat_id)))  # can't read ahead
    seen = max(0, min(details.reactions, get_reaction_count(chat_id)))  # only for your own unread count
    if get_privacy(user_id)["read_receipts"]:
        save_progress(chat_id, user_id, delivered=count, read=count, reactions_seen=seen)
        if not get_group(chat_id):  # in a big group this would be constant
            changed(chat_id)
    else:  # clears your unread badge without telling anyone
        save_progress(chat_id, user_id, delivered=count, private_read=count, reactions_seen=seen)
    live.tell([user_id])
    return {"ok": True}


@router.post("/chats/{chat_id}/messages")
def send(chat_id: Id, message: Message, user_id: str = Depends(current_user)):
    require_can_send(chat_id, user_id)
    limit("message", user_id, 300, 60)
    data = decode(message.ciphertext)
    require_current_key(chat_id, data)
    message_id = post_message(chat_id, user_id, data)
    changed(chat_id, news_from=user_id)
    return {"id": message_id}


@router.put("/chats/{chat_id}/messages/{message_id}")
def edit(chat_id: Id, message_id: int, message: Message, user_id: str = Depends(current_user)):
    require_can_send(chat_id, user_id)
    limit("message", user_id, 300, 60)
    data = decode(message.ciphertext)
    require_current_key(chat_id, data)
    if not change_message(chat_id, message_id, user_id, data):
        raise HTTPException(status_code=404, detail="That message can't be edited")
    changed(chat_id)
    return {"ok": True}


@router.delete("/chats/{chat_id}/messages/{message_id}")
def delete(chat_id: Id, message_id: int, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    if not change_message(chat_id, message_id, user_id, None):
        raise HTTPException(status_code=404, detail="That message can't be deleted")
    changed(chat_id)
    return {"ok": True}


@router.post("/chats/{chat_id}/images")
def send_image(chat_id: Id, photo: Photo, user_id: str = Depends(current_user)):
    require_can_send(chat_id, user_id)
    limit("file", user_id, 60, 60)
    details, image = decode(photo.ciphertext), decode(photo.image)
    if stored_bytes(user_id) + len(image) > MAX_USER_MB * 1_048_576:
        raise HTTPException(status_code=409, detail=f"Your files already take up {MAX_USER_MB} MB here. Delete some first.")
    require_current_key(chat_id, details, image)
    message_id = post_message(chat_id, user_id, details, image)
    changed(chat_id, news_from=user_id)
    return {"id": message_id}


@router.get("/chats/{chat_id}/images/{message_id}")
def read_image(chat_id: Id, message_id: int, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    image = get_image(chat_id, message_id)
    if not image:
        raise HTTPException(status_code=404, detail="That file was deleted or has expired")
    return {"image": to_text(image)}


@router.put("/chats/{chat_id}/messages/{message_id}/reactions")
def react(chat_id: Id, message_id: int, reactions: Reactions, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    data = None if reactions.ciphertext is None else decode(reactions.ciphertext)
    limit("message", user_id, 300, 60)
    if data is not None:  # taking one back is always fine
        require_can_send(chat_id, user_id)
        require_current_key(chat_id, data)
    if not set_reaction(chat_id, message_id, user_id, data):
        raise HTTPException(status_code=404, detail="That message was deleted")
    changed(chat_id, news_from=user_id if data else None)
    return {"ok": True}
