"""Inviting people, and chats as a whole."""
from fastapi import APIRouter, Depends, HTTPException

from dependencies import (
    changed, current_user, from_text, people_in, require_can_send, require_group, require_invitable,
    require_member,
)
from models.accounts import find_user
from models.chats import (
    accept_invite, create_dm, delete_chat, delete_invite, delete_key_ciphertext, get_missing_chats,
)
from models.groups import get_group
from models.vault import forget_vault_key
from schemas import Id, Accept, ChatIds, Invite
from services import live
from services.limits import limit

router = APIRouter()


@router.post("/invites", status_code=201)
def invite(details: Invite, user_id: str = Depends(current_user)):
    limit("invite", user_id, 60, 3600)
    other = find_user(details.username)
    if other is None:
        raise HTTPException(status_code=404, detail="There's no user with that name")
    if other == user_id:
        raise HTTPException(status_code=400, detail="You can't invite yourself")
    require_invitable(user_id, other)
    chat_id = create_dm(user_id, other, from_text(details.public_key, 1184))
    if chat_id is None:
        raise HTTPException(status_code=409, detail="You already have a chat or an invite with them")
    if not details.sync_key:
        forget_vault_key(user_id, chat_id)
    changed(chat_id, news_from=user_id)
    return {"chat_id": chat_id}


@router.post("/chats/{chat_id}/accept")
def accept(chat_id: Id, details: Accept, user_id: str = Depends(current_user)):
    require_can_send(chat_id, user_id)
    if not accept_invite(chat_id, user_id, from_text(details.key_ciphertext, 1088)):
        raise HTTPException(status_code=409, detail="There's no invite to accept")
    changed(chat_id)
    return {"ok": True}


@router.delete("/chats/{chat_id}")
def remove_chat(chat_id: Id, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)  # either person can delete it, for both
    if get_group(chat_id):
        require_group(chat_id, user_id, owner=True)
    people = people_in(chat_id)
    delete_chat(chat_id)
    live.tell(people)
    return {"ok": True}


@router.post("/chats/deleted")
def deleted_chats(details: ChatIds, user_id: str = Depends(current_user)):
    """Lets an app find out which of its saved keys are for chats that are gone."""
    return {"ids": get_missing_chats(details.ids)}


@router.delete("/invites/{chat_id}")
def remove_invite(chat_id: Id, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)  # either person can end a pending invite
    people = people_in(chat_id)
    if not delete_invite(chat_id):
        raise HTTPException(status_code=409, detail="That invite was already accepted")
    live.tell(people)
    return {"ok": True}


@router.delete("/chats/{chat_id}/key-ciphertext")
def key_received(chat_id: Id, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    delete_key_ciphertext(chat_id, user_id)
    changed(chat_id)
    return {"ok": True}
