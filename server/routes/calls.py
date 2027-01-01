"""Calls and shared screens."""
import asyncio
import base64
import json

from fastapi import APIRouter, Depends, HTTPException, WebSocket

from config import CAN_CALL
from dependencies import changed, current_user, require_member, require_unblocked
from models.blocks import has_blocked
from models.chats import get_chat, get_chat_members
from models.groups import get_group
from models.sessions import get_token_user
from schemas import Id, NewCall
from services.calls import CALLS, decline, join, share_screen, start_call, watch_screen
from services.limits import limit

router = APIRouter()


def require_callable(chat_id, user_id):
    """Returns the ID of the person who'd be called, or None in a group."""
    require_member(chat_id, user_id)
    if get_group(chat_id):
        return None
    others = [member for member in get_chat_members(chat_id) if member != user_id]
    if len(others) != 1:
        raise HTTPException(status_code=400, detail="There's nobody to call")
    if get_chat(chat_id)[3] is not None:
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
@router.post("/chats/{chat_id}/call", status_code=201)
async def call(chat_id: Id, details: NewCall, user_id: str = Depends(current_user)):
    if not CAN_CALL:
        raise HTTPException(status_code=501, detail="This server doesn't support calls")
    limit("call", user_id, 30, 600)
    other_id = await asyncio.to_thread(require_callable, chat_id, user_id)
    problem = start_call(details.call_id, chat_id, user_id, other_id, details.ticket, may_call, changed)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    await asyncio.to_thread(changed, chat_id, user_id)  # so it rings on phones too
    return {"ok": True}


@router.delete("/calls/{call_id}")
async def decline_call(call_id: str, user_id: str = Depends(current_user)):
    call = CALLS.get(call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="That call already ended")
    await asyncio.to_thread(require_member, call.chat_id, user_id)
    await decline(call, user_id)
    return {"ok": True}


@router.websocket("/calls/{call_id}")
async def call_sound(socket: WebSocket, call_id: str):
    await socket.accept()
    try:  # the first message says who it is
        hello = json.loads(await asyncio.wait_for(socket.receive_text(), 10))
        token, session, opus = hello["token"], hello["session"], hello.get("opus") is True
        if not isinstance(token, str) or len(base64.b64decode(session, validate=True)) != 32:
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


@router.websocket("/calls/{call_id}/screen")
async def call_screen(socket: WebSocket, call_id: str):
    """For sharing a screen or camera, or watching someone's."""
    await socket.accept()
    try:  # the first message says who it is, and which of the two
        hello = json.loads(await asyncio.wait_for(socket.receive_text(), 10))
        token, session, sharer = hello["token"], hello.get("session"), hello.get("watch")
        video = hello.get("video", 0)
        if not isinstance(token, str) or video not in (0, 1, 2) or not (isinstance(sharer, str) or len(base64.b64decode(session, validate=True)) == 16):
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
