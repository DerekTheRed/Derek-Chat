"""Settings for this device only, including muted and pinned chats."""
import json
import math
import time
from datetime import datetime

from . import state, storage

# Settings for this device only
_client_file = storage.DATA / "settings.json"
# Chats you've muted on this device, like {"<server>:<your id>:<chat id>": when it ends, or null for never}
_mute_file = storage.DATA / "mutes.json"
_mutes = None  # what's in that file, once it's been read
_pin_file = storage.DATA / "pins.json"  # a list of pinned chats, in the order they were pinned
_pins = None


def _load_mutes():
    global _mutes
    if _mutes is None:
        try:
            _mutes = dict(json.loads(_mute_file.read_text()))
        except (OSError, ValueError, TypeError):
            _mutes = {}
    return _mutes


def set_mute(chat_id, end):
    """end is a time in seconds, math.inf for until it's turned off, or None to unmute."""
    mutes, key, now = _load_mutes(), storage.key_name(f"{state.MY_ID}:{chat_id}"), time.time()
    kept = {name: until for name, until in mutes.items() if name != key and (until is None or until > now)}
    if end is not None:
        kept[key] = None if end == math.inf else end
    if kept != mutes:
        mutes.clear()
        mutes.update(kept)
        try:
            storage.write_private(_mute_file, json.dumps(mutes, indent=2))
        except OSError as error:
            print(f"Couldn't save muted chats: {error}")  # still muted until the app quits


def mute(chat, seconds):
    """Stops notifications for this long. math.inf means until it's turned off."""
    set_mute(state.CHAT_IDS[chat], time.time() + seconds)


def unmute(chat):
    set_mute(state.CHAT_IDS[chat], None)


def muted_until(chat):
    """When it ends, math.inf if it doesn't, or None if it isn't muted."""
    mutes, key = _load_mutes(), storage.key_name(f"{state.MY_ID}:{state.CHAT_IDS.get(chat)}")
    if key not in mutes:
        return None
    end = math.inf if mutes[key] is None else mutes[key]
    return end if end > time.time() else None


def mute_label(chat):
    """Like "Muted until 22:30", or "" if it isn't."""
    end = muted_until(chat)
    if end is None:
        return ""
    if end == math.inf:
        return "Muted"
    when = datetime.fromtimestamp(end)
    if when.date() == datetime.now().date():
        return f"Muted until {when:%H:%M}"
    year = "" if when.year == datetime.now().year else f" {when.year}"
    return f"Muted until {when:%b} {when.day}{year}, {when:%H:%M}"


def _load_pins():
    global _pins
    if _pins is None:
        try:
            _pins = [str(name) for name in json.loads(_pin_file.read_text())]
        except (OSError, ValueError, TypeError):
            _pins = []
    return _pins


def set_pin(chat_id, pinned):
    pins, key = _load_pins(), storage.key_name(f"{state.MY_ID}:{chat_id}")
    if (key in pins) == pinned:
        return
    pins.append(key) if pinned else pins.remove(key)
    try:
        storage.write_private(_pin_file, json.dumps(pins, indent=2))
    except OSError as error:
        print(f"Couldn't save pinned chats: {error}")  # still pinned until the app quits


def set_pinned(chat, pinned):
    set_pin(state.CHAT_IDS[chat], pinned)


def pin_place(chat):
    """Where it comes among pinned chats, counting from 0 for the first one pinned. None if it isn't."""
    pins, key = _load_pins(), storage.key_name(f"{state.MY_ID}:{state.CHAT_IDS.get(chat)}")
    return pins.index(key) if key in pins else None


def _load_client_settings():
    try:
        saved = json.loads(_client_file.read_text())
        state.CLIENT.update({name: saved[name] for name in state.CLIENT if type(saved.get(name)) is type(state.CLIENT[name])})
    except (OSError, ValueError, AttributeError):
        pass  # nothing saved yet


def set_client_setting(name, value):
    """Returns None, or a message to show."""
    state.CLIENT[name] = value
    try:
        storage.write_private(_client_file, json.dumps(state.CLIENT, indent=2))
    except OSError:
        return "Couldn't save that setting, so it only lasts until you quit"
    return None


_load_client_settings()


def call_volume(user_id):
    """How loud someone is in calls, in percent. It's remembered for each person."""
    volume = state.CLIENT["volumes"].get(storage.key_name(f"user_{user_id}"), 100)
    return volume if type(volume) is int and 0 <= volume <= 500 else 100


def set_call_volumes(volumes):
    """volumes is {user ID: percent}."""
    set_client_setting("volumes", {**state.CLIENT["volumes"], **{
        storage.key_name(f"user_{user_id}"): volume for user_id, volume in volumes.items()}})
