"""The one database that everything is in."""
import os
import secrets
import sqlite3
import sys
import threading
import uuid
from contextlib import contextmanager

from config import DATABASE, DATABASE_VERSION

# People, chats and devices have random IDs (see new_id), and messages are numbered separately in each chat. Apps get to
# see those, so IDs that count up would tell everyone how many there are on the server
SCHEMA = """
CREATE TABLE IF NOT EXISTS server (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    server_id TEXT NOT NULL);  -- made once, so apps can recognise this server even if its address changes

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,  -- "Sam" and "sam" would be too easy to mix up
    password_record TEXT NOT NULL,
    last_active TIMESTAMP);

-- One row for each device that's logged in
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_used TIMESTAMP DEFAULT CURRENT_TIMESTAMP);

-- How to wake up a phone, see services/push.py
CREATE TABLE IF NOT EXISTS push_tokens (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    token TEXT NOT NULL UNIQUE);

CREATE TABLE IF NOT EXISTS privacy (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    read_receipts INTEGER NOT NULL DEFAULT 1,
    show_online INTEGER NOT NULL DEFAULT 1,
    allow_invites INTEGER NOT NULL DEFAULT 1);

CREATE TABLE IF NOT EXISTS avatars (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    image BLOB NOT NULL);

CREATE TABLE IF NOT EXISTS blocks (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blocked_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, blocked_id));

CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,  -- CHAT_VERSION when it was made
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    reaction_count INTEGER NOT NULL DEFAULT 0,  -- how many times reactions here have changed
    -- Only for chats between two people, until both have the key
    invited_by TEXT,
    public_key BLOB,
    key_ciphertext BLOB,
    -- Only for groups. The name is encrypted by whoever title_by is
    is_group INTEGER NOT NULL DEFAULT 0,
    title BLOB,
    title_by TEXT,
    owner_id TEXT,
    epoch INTEGER NOT NULL DEFAULT 0,  -- which key it's on. It changes when someone leaves, counting from 1
    rekey INTEGER NOT NULL DEFAULT 0);

-- How far everyone is, as a number of messages. private_read is for people with read receipts off. Nobody else is
-- told about that one, it only keeps their own unread counts right
CREATE TABLE IF NOT EXISTS chat_members (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    delivered INTEGER NOT NULL DEFAULT 0,
    read INTEGER NOT NULL DEFAULT 0,
    private_read INTEGER NOT NULL DEFAULT 0,
    reactions_seen INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, user_id));
CREATE INDEX IF NOT EXISTS members_by_user ON chat_members (user_id);

-- Every message is encrypted, and only the apps have the keys
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,  -- never leaves the server
    number INTEGER NOT NULL,  -- its place in the chat, counting from 1. This is what apps know it by
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    sender_id TEXT NOT NULL REFERENCES users(id),
    ciphertext BLOB NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    changes INTEGER NOT NULL DEFAULT 0,  -- how many times it's been edited or deleted
    deleted INTEGER NOT NULL DEFAULT 0,
    event TEXT);  -- set when it isn't from a person, like "joined" or "removed:<user ID>"
CREATE UNIQUE INDEX IF NOT EXISTS messages_by_chat ON messages (chat_id, number);
CREATE INDEX IF NOT EXISTS messages_by_sender ON messages (sender_id);

-- Encrypted photos and files, kept apart so loading a chat doesn't load every file in it
CREATE TABLE IF NOT EXISTS images (
    message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    image BLOB NOT NULL);

CREATE TABLE IF NOT EXISTS reactions (
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ciphertext BLOB NOT NULL,
    number INTEGER NOT NULL,  -- the chat's reaction_count when it was added
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (message_id, user_id));

-- A person is "invited", then "joining" once they accept, then "joined" once a member has sent them the keys.
-- Only joined people are in chat_members, so everyone else is kept out of the messages
CREATE TABLE IF NOT EXISTS group_people (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    state TEXT NOT NULL,
    public_key BLOB,
    place INTEGER,  -- the order people joined in
    PRIMARY KEY (chat_id, user_id));

-- Every member has their own encrypted copy of every epoch's key
CREATE TABLE IF NOT EXISTS group_keys (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    epoch INTEGER NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    data BLOB NOT NULL,
    PRIMARY KEY (chat_id, epoch, user_id));

-- Signed by the members, see services/group_history.py
CREATE TABLE IF NOT EXISTS group_log (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    entry TEXT NOT NULL,
    PRIMARY KEY (chat_id, number));

-- Encrypted with the group's key. user_id is whoever chose it, which is needed to open it
CREATE TABLE IF NOT EXISTS group_pictures (
    chat_id TEXT PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    user_id TEXT NOT NULL,
    image BLOB NOT NULL);

-- proof is something encrypted with the account key, so apps can tell if they have the right one
CREATE TABLE IF NOT EXISTS vaults (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    proof BLOB NOT NULL,
    version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS vault_keys (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    data BLOB NOT NULL,
    PRIMARY KEY (user_id, chat_id));
-- Chats whose keys someone doesn't want kept here
CREATE TABLE IF NOT EXISTS vault_off (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, chat_id));
"""


def _open():
    conn = sqlite3.connect(DATABASE, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA secure_delete = ON")  # overwrites deleted data in the file too
    return conn


_here = threading.local()  # the connection that this thread is reading with


@contextmanager
def reading():
    """Inside another one, this uses the same connection, because opening one takes longer than most questions."""
    conn = getattr(_here, "conn", None)
    if conn is not None:
        yield conn
        return
    _here.conn = conn = _open()
    try:
        yield conn
    finally:
        _here.conn = None
        conn.close()


@contextmanager
def writing():
    """Nobody else can change anything in the meantime. If something goes wrong, none of it happens."""
    conn = _open()
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def new_id():
    return str(uuid.uuid4())


def check_database():
    """Stops the server if the database is from a version that it can't use."""
    if not DATABASE.exists():
        return
    conn = sqlite3.connect(DATABASE)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
    if version != DATABASE_VERSION:
        sys.exit(f"{DATABASE} is from another version of the server, so it can't be used. To start over with an empty one, "
                 "move or delete that file and start the server again.")


def init_database():
    os.umask(0o077)  # everything the server saves is only for the account that runs it
    DATABASE.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DATABASE)
    try:
        conn.execute("PRAGMA auto_vacuum = INCREMENTAL")  # lets the file get smaller. Only works before there are tables
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {DATABASE_VERSION}")
        conn.execute("INSERT OR IGNORE INTO server VALUES (1, ?)", (secrets.token_hex(16),))
        conn.commit()
    finally:
        conn.close()


def get_server_id():
    with reading() as conn:
        return conn.execute("SELECT server_id FROM server").fetchone()[0]


def shrink():
    """Gives space left by deleted things back to the disk, a little at a time so nobody has to wait."""
    with reading() as conn:
        while conn.execute("PRAGMA freelist_count").fetchone()[0] > 0:
            before = conn.execute("PRAGMA page_count").fetchone()[0]
            conn.execute("PRAGMA incremental_vacuum(2000)").fetchall()
            if conn.execute("PRAGMA page_count").fetchone()[0] >= before:
                break
