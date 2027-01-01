"""The encrypted copies of people's chat keys."""
from fastapi import APIRouter, Depends, HTTPException

from dependencies import current_user, decode, require_member, to_text
from models.vault import allow_vault_key, create_vault, forget_vault_key, get_vault, save_vault_key
from schemas import Id, Vault, VaultKey
from services import live

router = APIRouter()


@router.get("/me/vault")
def read_vault(user_id: str = Depends(current_user)):
    vault = get_vault(user_id)
    if vault is None:
        raise HTTPException(status_code=404, detail="There's no account key yet")
    proof, keys = vault
    return {"proof": to_text(proof), "keys": {str(chat_id): to_text(data) for chat_id, data in keys.items()}}


@router.post("/me/vault", status_code=201)
def new_vault(details: Vault, user_id: str = Depends(current_user)):
    if not create_vault(user_id, decode(details.proof)):
        raise HTTPException(status_code=409, detail="This account already has an account key")
    live.tell([user_id])
    return {"ok": True}


@router.put("/me/vault")
def replace_vault(details: Vault, user_id: str = Depends(current_user)):
    create_vault(user_id, decode(details.proof), replace=True)
    live.tell([user_id])
    return {"ok": True}


@router.put("/me/vault/{chat_id}")
def add_to_vault(chat_id: Id, details: VaultKey, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    version = save_vault_key(user_id, chat_id, decode(details.data), details.vault_id)
    if version is None:
        raise HTTPException(status_code=409, detail="This was changed on another device")
    live.tell([user_id])
    return {"version": version}


@router.delete("/me/vault/{chat_id}")
def remove_from_vault(chat_id: Id, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    forget_vault_key(user_id, chat_id)
    live.tell([user_id])
    return {"ok": True}


# The key itself comes later, from whichever device has it
@router.post("/me/vault/{chat_id}")
def allow_in_vault(chat_id: Id, user_id: str = Depends(current_user)):
    require_member(chat_id, user_id)
    allow_vault_key(user_id, chat_id)
    live.tell([user_id])
    return {"ok": True}
