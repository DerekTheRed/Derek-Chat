"""What apps send, and how big it can be."""
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from config import MAX_FILE_TEXT, MAX_MESSAGE_TEXT


# What people, chats and devices are known by. They're random, see new_id() in database.py
Id = Annotated[str, StringConstraints(pattern="^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]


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
    username: str = Field(max_length=100)
    password_hash: str = Field(max_length=200)  # hashed by the app, the server never sees the password
    device: str = Field(default="Unknown device", max_length=100)  # shown in your list of devices


class Signup(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_]{1,20}$")
    password_hash: str = Field(max_length=200)


class NewUsername(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_]{1,20}$")
    password_hash: str = Field(max_length=200)  # current password, hashed with the current username
    new_password_hash: str = Field(max_length=200)  # same password, hashed with the new username


class NewPassword(BaseModel):
    password_hash: str = Field(max_length=200)
    new_password_hash: str = Field(max_length=200)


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
    username: str = Field(max_length=100)
    person_id: Id | None = None  # who the app was told that is
    entry: str = Field(default="", max_length=3000)  # the owner signing it, see group_history.py. Empty to only look them up


class GroupEntry(BaseModel):
    kind: str
    entry: str = Field(max_length=3000)
    person_id: Id | None = None


class GroupRemove(BaseModel):
    entry: str | None = Field(default=None, max_length=3000)


class GroupAccept(BaseModel):
    public_key: str


class NewKey(BaseModel):
    epoch: int
    keys: dict[Id, str]  # user ID -> the key, encrypted for them
    entry: str = Field(max_length=3000)


class Welcome(BaseModel):
    public_key: str  # what the keys were encrypted for
    keys: list[str]
    entry: str = Field(max_length=3000)


class Avatar(BaseModel):
    image: str = Field(max_length=400_000)  # base64 PNG


class Privacy(BaseModel):
    # Leave one out to keep it as it is
    read_receipts: bool | None = None
    show_online: bool | None = None
    allow_invites: bool | None = None


class PushToken(BaseModel):
    token: str | None = Field(max_length=4096)


class DeleteAccount(BaseModel):
    password_hash: str = Field(max_length=200)
    entries: dict[Id, str] = {}  # group ID -> signing that you left it


class ChatIds(BaseModel):
    ids: list[Id] = Field(max_length=10_000)
