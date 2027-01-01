"""Saving things on this computer, mostly keys."""
import base64
import json
import os
import re
import sqlite3
import time
from pathlib import Path

from . import state

# Everything this app saves. On Android it can't be next to the code, because updates replace that whole folder
DATA = Path(os.environ.get("DEREK_CHAT_DATA") or Path(__file__).resolve().parent.parent / "data")
DATA.mkdir(mode=0o700, exist_ok=True)
_key_file = DATA / "keys.json"
# Per chat: how far your newest message got, like {"<server>:<chat id>": {"message": 4, "status": "read"}}
receipt_file = DATA / "receipts.json"
# Which messages this device has seen, so the server can't swap them, repeat them or leave them out. Not what they say
_history_path = DATA / "history.db"
_key_backup = _key_file.with_suffix(".backup.json")
ARCHIVE_DAYS = 30  # how long keys are kept after the server says they aren't needed


def extension(name):
    return name.rpartition(".")[2].lower() if "." in name else ""


def safe_name(name):
    """A file name that can't point at another folder or disguise what it is."""
    name = str(name).replace("\\", "/").rpartition("/")[2]
    # isprintable is False for control characters and the ones that reverse text direction
    name = "".join(c for c in name if c.isprintable() and c not in '<>:"|?*').strip(" .")
    if len(name) > 100:
        ending = extension(name)[:10]
        name = name[:88] + (f".{ending}" if ending else "")
    return name or "file"


def write_private(path, text):
    """Saves a file that only you can read. It's complete before it replaces the old one, even if the power goes out."""
    temp = path.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    temp.replace(path)


def parse_json(data):
    """json.loads, but something made to be very hard to read is just an ordinary error."""
    try:
        return json.loads(data)
    except RecursionError:
        raise ValueError("Too deep") from None


def saved_text(name):
    value = read_keys().get(name)
    return base64.b64decode(value).decode() if value else None


def key_name(name):
    """Chat IDs repeat between servers, so each server's keys are kept apart."""
    return f"{state.SERVER_ID}:{name}"


def archive(names):
    """Puts keys away instead of erasing them, because only the server says they aren't needed and it could be wrong."""
    stored = read_keys()
    save_keys({change: value for name in names if name in stored for change, value in (
        (f"old:{int(time.time())}:{name}", base64.b64decode(stored[name])), (name, None))})


def archived(name):
    """Keys that were put away under this name, newest first."""
    found = [(int(when), value) for entry, value in read_keys().items() if entry.startswith("old:")
             for when, _, old_name in [entry[4:].partition(":")] if old_name == name]
    return [base64.b64decode(value) for _, value in sorted(found, reverse=True)]


def to_base64(data):
    return base64.b64encode(data).decode()


_files = {}  # path -> (what it was like when it was read, what was in it)


def read_file(path):
    """What's in a JSON file. It's only read again if it changed, because this happens many times a minute. Make a copy
    before changing what you get."""
    found = path.stat()
    stamp = found.st_mtime_ns, found.st_size, found.st_ino
    if _files.get(path, (None,))[0] != stamp:
        _files[path] = stamp, json.loads(path.read_text(encoding="utf-8"))
    return _files[path][1]


def read_keys():
    """If the file is damaged, its backup is used. The damaged one is kept in case something can be saved from it."""
    damaged = False
    for path in (_key_file, _key_backup):
        try:
            found = read_file(path)
            if isinstance(found, dict):
                return found
            damaged = True
        except FileNotFoundError:
            pass
        except ValueError:
            damaged = True
    if damaged and _key_file.exists():
        _key_file.replace(_key_file.with_suffix(f".damaged-{int(time.time())}.json"))
    return {}


def save_keys(changes):
    """Re-reads the file first, so another copy of the app doesn't get overwritten.
    A value of None removes that entry."""
    before = read_keys()
    stored = dict(before)
    for name, value in changes.items():
        if value is None:
            stored.pop(name, None)
        else:
            stored[name] = to_base64(value)
    if stored != before:
        text = json.dumps(stored, indent=2)
        write_private(_key_file, text)
        write_private(_key_backup, text)


def history_name(chat_id):
    return key_name(f"{state.MY_ID}:{chat_id}")


class history_file:
    """with history_file() as db: saves the changes at the end and closes it."""

    def __enter__(self):
        if not _history_path.exists():
            os.close(os.open(_history_path, os.O_WRONLY | os.O_CREAT, 0o600))
        self.db = sqlite3.connect(_history_path)
        self.db.execute("CREATE TABLE IF NOT EXISTS seen (chat TEXT, message INTEGER, inner TEXT, revision INTEGER, "
                        "deleted INTEGER, PRIMARY KEY (chat, message))")
        self.db.execute("CREATE TABLE IF NOT EXISTS logs (chat TEXT PRIMARY KEY, entries TEXT)")
        return self.db

    def __exit__(self, kind, *_):
        if kind is None:
            self.db.commit()
        self.db.close()


def is_uuid(value):
    """For the IDs of people, chats and devices."""
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value) is not None


def is_number(value):
    """For messages, which are numbered separately in each chat."""
    return type(value) is int and 0 < value < 2 ** 53
