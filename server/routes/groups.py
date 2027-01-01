"""Groups, and passing on their keys."""
from fastapi import APIRouter, Depends, HTTPException

from config import MAX_GROUP_MEMBERS
from dependencies import (
    changed, current_user, decode, from_text, people_in, require_current_key, require_group,
    require_invitable, to_text,
)
from models.accounts import find_user
from models.chats import get_reaction_count, save_progress
from models.groups import (
    accept_group, ask_for_new_key, claim_group, create_group, get_group, get_group_keys, get_group_picture,
    get_log, get_people, invite_person, log_missing, remove_person, set_group_picture, set_group_title,
    set_new_key, start_log, welcome,
)
from models.messages import count_messages
from models.privacy import get_privacy
from models.vault import forget_vault_key
from schemas import Id, Avatar, GroupAccept, GroupEntry, GroupInvite, GroupName, GroupRemove, NewGroup, NewKey, Welcome
from services import live, push
from services.group_history import PUBLIC_KEY
from services.limits import limit

router = APIRouter()


def wrapped_key(text):
    data = decode(text)
    if not 1100 < len(data) < 1300:
        raise HTTPException(status_code=400, detail="Bad key data")
    return data


@router.post("/groups", status_code=201)
def new_group(details: NewGroup, user_id: str = Depends(current_user)):
    limit("group", user_id, 30, 3600)
    chat_id = create_group(user_id, from_text(details.public_key, PUBLIC_KEY))
    if not details.sync_key:
        forget_vault_key(user_id, chat_id)
    return {"chat_id": chat_id}


@router.put("/groups/{chat_id}/name")
def name_group(chat_id: Id, details: GroupName, user_id: str = Depends(current_user)):
    require_group(chat_id, user_id, owner=True)
    data = decode(details.ciphertext)
    require_current_key(chat_id, data)
    set_group_title(chat_id, user_id, data)
    changed(chat_id)
    return {"ok": True}


@router.get("/groups/{chat_id}")
def group_details(chat_id: Id, user_id: str = Depends(current_user)):
    group = require_group(chat_id, user_id)
    return {"epoch": group["epoch"], "rekey": bool(group["rekey"]), "log": get_log(chat_id),
            "keys": [to_text(data) for data in get_group_keys(chat_id, user_id)],
            "people": [{"id": person, "state": state, "public_key": to_text(public_key)}
                       for person, _, state, public_key in get_people(chat_id)]}


@router.post("/groups/{chat_id}/people", status_code=201)
def add_to_group(chat_id: Id, details: GroupInvite, user_id: str = Depends(current_user)):
    require_group(chat_id, user_id, owner=True)
    limit("lookup", user_id, 200, 3600)
    other = find_user(details.username)
    if other is None:
        raise HTTPException(status_code=404, detail="There's no user with that name")
    if other != user_id:
        require_invitable(user_id, other)
    if not details.entry:  # the app needs their ID before it can sign anything about them
        return {"id": other}
    limit("invite", user_id, 60, 3600)
    if details.person_id != other:
        raise HTTPException(status_code=409, detail="The group just changed. Try again.")
    problem = invite_person(chat_id, other, MAX_GROUP_MEMBERS, user_id, details.entry)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    changed(chat_id)
    push.notify({other})
    return {"id": other}


@router.post("/groups/{chat_id}/log", status_code=201)
def add_to_history(chat_id: Id, details: GroupEntry, user_id: str = Depends(current_user)):
    """For the entries that don't come with something else. See services/group_history.py"""
    require_group(chat_id, user_id)
    if details.kind == "create":
        start_log(chat_id, user_id, details.entry)
    elif details.kind == "claim":
        claim_group(chat_id, user_id, details.entry)
    elif details.kind == "remove":
        log_missing(chat_id, user_id, details.person_id, details.entry)
    else:
        raise HTTPException(status_code=400, detail="Bad data")
    changed(chat_id)
    return {"ok": True}


@router.post("/groups/{chat_id}/rekey")
def rekey(chat_id: Id, user_id: str = Depends(current_user)):
    """For someone who was given a key that doesn't work, so they can at least read what comes next."""
    require_group(chat_id, user_id)
    limit("rekey", (chat_id, user_id), 3, 3600)
    ask_for_new_key(chat_id)
    changed(chat_id)
    return {"ok": True}


@router.post("/groups/{chat_id}/people/{person_id}/remove")
def remove_from_group(chat_id: Id, person_id: Id, details: GroupRemove, user_id: str = Depends(current_user)):
    if person_id != user_id:  # anyone can take themselves out, even from an invite
        require_group(chat_id, user_id, owner=True)
    people = people_in(chat_id)
    if get_group(chat_id) is None or not remove_person(
            chat_id, person_id, None if person_id == user_id else user_id, details.entry):
        raise HTTPException(status_code=404, detail="They aren't in this group")
    live.tell(people)
    return {"ok": True}


@router.post("/groups/{chat_id}/accept")
def join_group(chat_id: Id, details: GroupAccept, user_id: str = Depends(current_user)):
    if not accept_group(chat_id, user_id, from_text(details.public_key, PUBLIC_KEY)):
        raise HTTPException(status_code=409, detail="There's no invite to accept")
    changed(chat_id)
    return {"ok": True}


@router.post("/groups/{chat_id}/keys")
def new_group_key(chat_id: Id, details: NewKey, user_id: str = Depends(current_user)):
    require_group(chat_id, user_id)
    if not set_new_key(chat_id, details.epoch, {person: wrapped_key(key) for person, key in details.keys.items()}, user_id, details.entry):
        raise HTTPException(status_code=409, detail="The group just changed. Try again.")
    changed(chat_id)
    return {"ok": True}


@router.post("/groups/{chat_id}/people/{person_id}/welcome")
def let_in(chat_id: Id, person_id: Id, details: Welcome, user_id: str = Depends(current_user)):
    require_group(chat_id, user_id)
    if not welcome(chat_id, person_id, from_text(details.public_key, PUBLIC_KEY), [wrapped_key(k) for k in details.keys],
                   user_id, details.entry):
        raise HTTPException(status_code=409, detail="The group just changed. Try again.")
    # They can read the old messages, but those shouldn't all show up as unread
    count = count_messages(chat_id)
    save_progress(chat_id, person_id, delivered=count, reactions_seen=get_reaction_count(chat_id),
                  **{"read" if get_privacy(person_id)["read_receipts"] else "private_read": count})
    changed(chat_id)
    return {"ok": True}


@router.put("/groups/{chat_id}/picture")
def change_group_picture(chat_id: Id, details: Avatar, user_id: str = Depends(current_user)):
    require_group(chat_id, user_id)  # anyone in it can
    data = decode(details.image)
    require_current_key(chat_id, data)
    set_group_picture(chat_id, user_id, data)
    changed(chat_id)
    return {"ok": True}


@router.get("/groups/{chat_id}/picture")
def read_group_picture(chat_id: Id, user_id: str = Depends(current_user)):
    require_group(chat_id, user_id)
    picture = get_group_picture(chat_id)
    if picture is None:
        raise HTTPException(status_code=404, detail="No photo")
    version, chosen_by, image = picture
    return {"version": version, "user_id": chosen_by, "image": to_text(image)}
