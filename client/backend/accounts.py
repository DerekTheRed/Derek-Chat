"""Logging in, your account and your devices."""
import hashlib
import platform
import time
from urllib.error import HTTPError

from . import chats, groups, network, state, storage, times

HEARTBEAT_SECONDS = 30
_last_beat = None


def hash_password(username, password):
    """Slow hash done on this computer, so the server never sees the password. It's different on every server, so
    one can't use it to log in to another."""
    # Changing this salt or these settings later would break every existing login
    salt = f"chat-login:{state.SERVER_ID}:{username.casefold()}".encode()
    return hashlib.scrypt(password.encode(), salt=salt, n=2**16, r=8, p=1,
                          maxmem=128 * 1024 * 1024, dklen=32).hex()


def device_name():
    """What this computer is called in your list of devices, like "derek-pc (Fedora Linux)"."""
    system = {"Darwin": "macOS"}.get(platform.system(), platform.system()) or "Unknown system"
    if system == "Windows":
        system = f"Windows {platform.release()}"
    elif system == "Linux":
        try:
            system = platform.freedesktop_os_release()["NAME"]
        except (OSError, KeyError, AttributeError):
            pass
    name = platform.node().split(".")[0]
    return (f"{name} ({system})" if name else system)[:100]


def login(username, password):
    """Returns None if it worked, otherwise a message to show."""
    try:
        session = network.api("/login", {"username": username, "password_hash": hash_password(username, password),
                                  "device": device_name()})
        token, user_id = session["token"], session["user_id"]
        if not isinstance(token, str) or not storage.is_uuid(user_id):
            raise ValueError
    except OSError as error:
        return network.error_text(error)
    except (ValueError, KeyError, TypeError):
        return "The server sent something unexpected"
    state.TOKEN, state.MY_ID = token, user_id
    storage.save_keys({"token": state.TOKEN.encode(), storage.key_name("user"): state.MY_ID.encode()})  # stays logged in next time
    return chats.sync()


def resume_session():
    """Logs in with the saved token. Returns True if that worked."""
    token = storage.saved_text("token")
    if not token:
        return False
    try:
        if network.find_server() != state.SERVER_ID:  # before it gets the token
            return False
        state.TOKEN = token
        state.MY_ID = network.api("/me")["user_id"]
        # It can't suddenly say you're someone else, because that's part of the encryption
        if not storage.is_uuid(state.MY_ID) or storage.saved_text(storage.key_name("user")) not in (None, state.MY_ID):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError) as error:
        if isinstance(error, HTTPError) and error.code == 401:
            storage.save_keys({"token": None})  # it was reset
        state.TOKEN = state.MY_ID = None
        return False
    storage.save_keys({storage.key_name("user"): state.MY_ID.encode(), storage.key_name("address"): state.SERVER.encode()})
    return chats.sync() is None


def logout():
    global _last_beat
    state.ACCOUNT_KEY = state.VAULT_STATE = state.NOTICE = None
    state.BLOCKED = {}
    state.NEW_ACCOUNT = False
    if state.TOKEN:
        try:
            network.api("/logout", method="POST", timeout=3)  # takes this device off your list
        except OSError:
            pass  # it was already logged out, or can't be reached
    _last_beat = None
    state.KEYS_CHECKED = False
    storage.save_keys({"token": None})  # chat keys stay
    state.TOKEN = state.MY_ID = state.USERNAME = None
    for data in (state.CHAT_IDS, state.MEMBERS, state.STATUS, state.ACTIVITY, state.KEYS, state.AVATARS, state.UNREAD, state.CHANGES, state.COUNTS, state.LOADED, state.LAST_ACTIVE, state.READ_SENT,
                 state.CALLS, state.TYPING, state.GROUPS, state.RINGS, state.LOGS, state.HIDDEN, state.MESSAGE_IDS, groups.settled, groups.asked_for_key, state.NAMES, state.GROUP_PICTURES, state.GROUP_NUMBERS, state.VAULT, state.VAULT_OFF, state.VAULT_TRIED):
        data.clear()
    state.PRIVACY.update(read_receipts=True, show_online=True, allow_invites=True)  # the next account has its own


def reset_token():
    """Signs out your other devices. Returns None, or a message to show."""
    try:
        state.TOKEN = network.api("/token/reset", method="POST")["token"]
    except OSError as error:
        return network.error_text(error)
    storage.save_keys({"token": state.TOKEN.encode()})
    return None


def get_devices():
    """Returns (list of devices, None), or (None, a message to show). This device comes first."""
    try:
        return [{"id": str(d["id"]), "name": str(d["name"]), "current": d["current"],
                 "active": times.how_long_ago(d["last_used"], 150, "Active now"),
                 "since": times.last_seen_label(d["created_at"])} for d in network.api("/me/devices")], None
    except OSError as error:
        return None, network.error_text(error)
    except (ValueError, KeyError, TypeError):
        return None, "The server sent something unexpected"


def log_out_device(device_id):
    """Returns None, or a message to show."""
    try:
        network.api(f"/me/devices/{device_id}", method="DELETE")
    except OSError as error:
        return network.error_text(error)
    return None


def change_username(new_name, password):
    """Returns None if it worked, otherwise a message to show."""
    try:
        # The password hash includes the username, so it has to be remade
        network.api("/me/username", {"username": new_name,
                              "password_hash": hash_password(state.USERNAME, password),
                              "new_password_hash": hash_password(new_name, password)}, method="PUT")
    except HTTPError as error:
        if error.code == 422:
            return "Usernames can have up to 20 letters, numbers and underscores"
        return network.error_text(error)
    except OSError as error:
        return network.error_text(error)
    state.USERNAME = new_name
    chats.sync()
    return None


def change_password(current, new):
    """Also signs out your other devices. Returns None, or a message to show."""
    try:
        state.TOKEN = network.api("/me/password", {"password_hash": hash_password(state.USERNAME, current),
                                      "new_password_hash": hash_password(state.USERNAME, new)},
                     method="PUT")["token"]
    except OSError as error:
        return network.error_text(error)
    storage.save_keys({"token": state.TOKEN.encode()})
    return None


def signup(username, password):
    """Creates the account and logs in. Returns None, or a message to show."""
    try:
        network.api("/signup", {"username": username, "password_hash": hash_password(username, password)})
    except HTTPError as error:
        if error.code == 422:
            return "Usernames can have up to 20 letters, numbers and underscores"
        return network.error_text(error)
    except OSError as error:
        return network.error_text(error)
    state.NEW_ACCOUNT = True
    return login(username, password)


def set_privacy(setting, on):
    """Changes "read_receipts" or "show_online". Returns None, or a message to show."""
    global _last_beat
    try:
        state.PRIVACY.update(network.api("/me/privacy", {setting: on}, method="PUT"))
    except OSError as error:
        return network.error_text(error)
    if setting == "read_receipts":
        state.READ_SENT.clear()  # so chats you open from now on follow the new setting
    else:
        _last_beat = None  # so you show as online again right away
    chats.sync()  # if this fails, the setting is still saved
    return None


def set_away(on):
    """on is True while the window is closed."""
    state.AWAY = on


def heartbeat():
    """Tells the server you're online, every so often. sync() calls this."""
    global _last_beat
    if state.AWAY:
        return
    if _last_beat is not None and time.monotonic() - _last_beat < HEARTBEAT_SECONDS:
        return
    try:
        network.api("/heartbeat", method="POST")
        _last_beat = time.monotonic()
    except OSError:
        pass  # tries again on the next sync


def set_push_token(token):
    """For phones: how the server can wake this one up. Returns None, or a message to show."""
    try:
        network.api("/me/push", {"token": token}, method="PUT")
    except OSError as error:
        return network.error_text(error)
    return None


def delete_account(password):
    """Deletes your account and all its chats. Returns None, or a message to show."""
    try:
        chats.sync()
        entries = {state.CHAT_IDS[name]: groups.goodbye(state.CHAT_IDS[name], state.MY_ID) for name in state.GROUPS}
        network.api("/me/delete", {"password_hash": hash_password(state.USERNAME, password), "entries": {chat_id: entry for chat_id, entry in entries.items() if entry}})
    except OSError as error:
        return network.error_text(error)
    chats.forget_chats(list(state.CHAT_IDS.values()))
    storage.save_keys({storage.key_name(f"account_{state.MY_ID}"): None})
    return None


def is_blocked(chat):
    """True if you've blocked the person in this chat. Never for groups."""
    return chat not in state.GROUPS and any(member in state.BLOCKED for member in state.MEMBERS.get(chat, ()))


def set_blocked(user_id, on):
    """Returns None, or a message to show."""
    try:
        network.api(f"/me/blocked/{user_id}", method="PUT" if on else "DELETE")
    except OSError as error:
        return network.error_text(error)
    return chats.sync()
