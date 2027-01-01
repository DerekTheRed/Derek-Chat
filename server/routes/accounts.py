"""Logging in, your account, and your settings."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from dependencies import bearer_token, changed_person, current_user, decode, is_contact, people_in, require_new_app, to_text
from models.accounts import check_login, create_user, delete_user, get_username, update_login
from models.avatars import get_avatar, make_avatar, set_avatar
from models.blocks import set_blocked
from models.chats import get_user_chats
from models.groups import remove_person
from models.privacy import get_privacy, set_privacy
from models.sessions import create_session, end_session, end_token, get_sessions, reset_token
from models.pushes import set_push_token
from schemas import Id, Avatar, DeleteAccount, Login, NewPassword, NewUsername, Privacy, PushToken, Signup
from services import live
from services.limits import address, forgive, limit

router = APIRouter()


def require_password(user_id, details):
    limit("password", user_id, 10, 900)
    if check_login(get_username(user_id), details.password_hash) != user_id:
        raise HTTPException(status_code=403, detail="Wrong password")
    forgive("password", user_id)


@router.post("/login")
def login(details: Login, request: Request, _: None = Depends(require_new_app)):
    # Counted for each place as well as each name, so nobody can lock someone else out of their account
    who = details.username.casefold(), address(request.scope)
    limit("login", who, 10, 900)
    limit("login from", who[1], 60, 900)
    limit("login as", who[0], 300, 3600)
    user_id = check_login(details.username, details.password_hash)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Wrong username or password")
    forgive("login", who)
    return {"user_id": user_id, "token": create_session(user_id, details.device)}


@router.post("/signup", status_code=201)
def signup(details: Signup, request: Request, _: None = Depends(require_new_app)):
    limit("signup", address(request.scope), 10, 3600)
    try:
        return {"user_id": create_user(details.username, details.password_hash)}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="That username is taken")


@router.post("/token/reset")
def new_token(user_id: str = Depends(current_user), token: str = Depends(bearer_token)):
    return {"token": reset_token(user_id, token)}  # logs out every other device


@router.post("/logout")
def logout(user_id: str = Depends(current_user), token: str = Depends(bearer_token)):
    end_token(token)
    return {"ok": True}


@router.get("/me/devices")
def devices(user_id: str = Depends(current_user), token: str = Depends(bearer_token)):
    return [{"id": session_id, "name": name, "created_at": created, "last_used": used, "current": bool(current)}
            for session_id, name, created, used, current in get_sessions(user_id, token)]


@router.delete("/me/devices/{device_id}")
def log_out_device(device_id: Id, user_id: str = Depends(current_user)):
    if not end_session(user_id, device_id):
        raise HTTPException(status_code=404, detail="That device is already logged out")
    return {"ok": True}


@router.put("/me/username")
def change_username(details: NewUsername, user_id: str = Depends(current_user)):
    require_password(user_id, details)
    try:
        update_login(user_id, details.username, details.new_password_hash)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="That username is taken")
    changed_person(user_id)
    return {"ok": True}


@router.put("/me/password")
def change_password(details: NewPassword, user_id: str = Depends(current_user),
                    token: str = Depends(bearer_token)):
    require_password(user_id, details)
    update_login(user_id, get_username(user_id), details.new_password_hash)
    return {"token": reset_token(user_id, token)}  # signs out every other device


@router.post("/me/delete")
def delete_account(details: DeleteAccount, user_id: str = Depends(current_user)):
    require_password(user_id, details)
    people = {user_id}.union(*(people_in(chat_id) for chat_id in get_user_chats(user_id)))
    for chat_id, entry in details.entries.items():  # so the others know it was really you who left
        try:
            remove_person(chat_id, user_id, None, entry)
        except ValueError:
            pass  # deleting the account takes you out anyway
    delete_user(user_id)
    live.tell(people)
    return {"ok": True}


@router.put("/me/blocked/{other_id}")
def block(other_id: Id, user_id: str = Depends(current_user)):
    # Only people you have a chat with, or the list of who you've blocked would tell you the name of anyone whose ID you have
    if other_id == user_id or not is_contact(user_id, other_id):
        raise HTTPException(status_code=404, detail="That user can't be blocked")
    set_blocked(user_id, other_id, True)
    live.tell([user_id, other_id])
    return {"ok": True}


@router.delete("/me/blocked/{other_id}")
def unblock(other_id: Id, user_id: str = Depends(current_user)):
    set_blocked(user_id, other_id, False)
    live.tell([user_id, other_id])
    return {"ok": True}


@router.put("/me/push")
def register_phone(details: PushToken, user_id: str = Depends(current_user), token: str = Depends(bearer_token)):
    """Where this phone can be woken up when there's something new. Without a token, it isn't anymore."""
    limit("push", user_id, 60, 3600)
    set_push_token(token, details.token)
    return {"ok": True}


@router.put("/me/privacy")
def change_privacy(details: Privacy, user_id: str = Depends(current_user)):
    set_privacy(user_id, details.read_receipts, details.show_online, details.allow_invites)
    changed_person(user_id)
    return get_privacy(user_id)


@router.put("/me/avatar")
def upload_avatar(details: Avatar, user_id: str = Depends(current_user)):
    image = make_avatar(decode(details.image))
    if image is None:
        raise HTTPException(status_code=400, detail="That photo can't be used")
    set_avatar(user_id, image)
    changed_person(user_id)
    return {"ok": True}


@router.get("/users/{other_id}/avatar")
def read_avatar(other_id: Id, user_id: str = Depends(current_user)):
    # Only you and people you have a chat or invite with can see your picture
    if other_id != user_id and not is_contact(user_id, other_id):
        raise HTTPException(status_code=403, detail="Not your contact")
    image = get_avatar(other_id)
    if image is None:
        raise HTTPException(status_code=404, detail="No photo")
    return {"image": to_text(image)}
