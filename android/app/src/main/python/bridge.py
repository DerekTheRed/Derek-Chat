"""What the phone app's screens use. It's the same backend as on the desktop, which the build copies here from
client/. The screens are in assets/web, and call() runs the functions below for them. JSON goes in and out."""
import base64
import hashlib
import json
import math
import os
import threading
from pathlib import Path

backend = state = None  # filled in by start(), because they look for your data as soon as they're loaded
FUNCTIONS, JOBS = {}, set()
LOCK = threading.RLock()  # everything except jobs takes turns, like in the desktop app's window
MAX_COLORED = 100_000  # characters. Longer files are shown in one color

media = {}  # "chat ID/message ID" -> a decrypted photo. Only in memory, never saved
last_file = (None, None)  # the same for the newest file opened, since those can be big
uploads = {}  # token -> [name, data, data without metadata or None] for what you're about to send
sending = {"done": 0}
call = {}  # the keys of the call you're in


class View:
    """What the screens were last told, so they only hear about changes. Like the desktop app's ChatWindow."""
    invites = None  # chat IDs of invites at the last check
    unread = None  # chat ID -> unread count at the last check
    previews = {}  # chat ID -> (activity it was made from, newest message)
    quiet = {}  # chat ID -> for each of their messages, whether it's only something like a call ending
    ringing = None  # {"id", "chat"} of the call there's a notification about, while the app is closed
    shown = None, None, 0  # the open chat, its messages, and a number that goes up when they change

    def forget(self):
        self.invites = self.unread = self.ringing = None
        self.previews, self.quiet = {}, {}
        self.shown = None, None, self.shown[2] + 1


view = View()


def start(folder, device):
    """Runs once, before anything else. folder is where everything gets saved."""
    global backend, state
    with LOCK:
        if backend:
            return
        os.environ["DEREK_CHAT_DATA"] = str(Path(folder, "data"))
        import backend as whole
        from backend import accounts
        backend, state = whole, whole.state
        whole.device_name = accounts.device_name = lambda: device


def function(run):
    FUNCTIONS[run.__name__] = run
    return run


def job(run):
    """For things that are slow or can't wait. They run beside each other, and don't change what's in state.py."""
    JOBS.add(run.__name__)
    return function(run)


def is_job(name):
    return name in JOBS


def call_function(name, arguments):
    """Returns {"ok": what it returned} or {"failed": True}, as JSON."""
    try:
        values = json.loads(arguments)
        if name in JOBS:
            return json.dumps({"ok": FUNCTIONS[name](*values)})
        with LOCK:
            return json.dumps({"ok": FUNCTIONS[name](*values)})
    except Exception as error:  # the screens shouldn't get stuck waiting, whatever it was
        print(f"{name} failed: {error!r}")
        return json.dumps({"failed": True})


def name_of(chat_id):
    """Chats are known by name in the backend, and that can change at any time."""
    return next((name for name, found in state.CHAT_IDS.items() if found == chat_id), None)


def with_chat(chat_id, work, *args):
    name = name_of(chat_id)
    return work(name, *args) if name else "This chat is gone"


# ---------- logging in ----------

@function
def boot():
    from ui.about import SECTIONS
    return {"logged_in": state.TOKEN is not None or backend.resume_session(), "server": state.SERVER,
            "version": state.VERSION, "about": list(SECTIONS.items()), "client": state.CLIENT,
            "locked": vault_hint()}


def vault_hint():
    return state.VAULT_STATE == "locked" and "nokey" in state.STATUS.values()


@function
def log_in(server, username, password, creating):
    view.forget()
    error = backend.set_server(server) or (backend.signup if creating else backend.login)(username, password)
    return {"error": error, "server": state.SERVER, "locked": vault_hint()}


@function
def log_out():
    backend.logout()
    forget_everything()


def forget_everything():
    global last_file
    media.clear()
    uploads.clear()
    call.clear()
    last_file = None, None
    view.forget()


# ---------- staying up to date ----------

@function
def refresh(open_id, looking, have):
    """Checks the server, and returns everything the screens show. open_id is the open chat, looking is whether
    it's really in front of you, and have is the number of the messages that the screen already has."""
    error = backend.sync()
    if error == "Not logged in":
        backend.logout()
        forget_everything()
        return {"logged_out": True}
    new = check_unread(open_id if looking else None)
    opened = open_chat(open_id, looking, have)
    return {"error": error, "chats": chats(), "open": opened, "news": new, "me": me(), "calls": calls(),
            "notice": notice(), "token": state.TOKEN, "server": state.SERVER, "can_watch": state.CAN_WATCH, "can_push": state.CAN_PUSH,
            "can_call": state.CAN_CALL, "client": state.CLIENT, "privacy": state.PRIVACY, "limits": state.LIMITS,
            "max_message": state.MAX_MESSAGE_LENGTH, "vault": state.VAULT_STATE}


def me():
    return {"id": state.MY_ID, "name": state.USERNAME, "picture": backend.picture_version(state.USERNAME)}


def notice():
    if not state.NOTICE:
        return None
    return {"text": state.NOTICE["text"], "seen": state.CLIENT["notice_seen"] == state.NOTICE["id"]}


@function
def notice_seen():
    if state.NOTICE:
        backend.set_client_setting("notice_seen", state.NOTICE["id"])


def _order(name):
    """Pinned chats first, in the order they were pinned. Then invites to you, ones you sent, and the rest by newest
    message. Biggest goes first."""
    place = backend.pin_place(name)
    if place is not None:
        return 3, -place, ""
    last, created = state.ACTIVITY[name]
    return {"invite": 2, "waiting": 1}.get(state.STATUS[name], 0), 0, last or created


def chats():
    found = []
    for name in sorted(state.CHAT_IDS, key=_order, reverse=True):
        status, chat_id = state.STATUS[name], state.CHAT_IDS[name]
        subtitle = {"invite": "Group invite" if name in state.GROUPS else "Invited you", "waiting": "Invite sent",
                    "joining": "Joining…", "old": backend.OLD_CHAT}.get(status, "Chat key needed")
        found.append({
            "id": chat_id, "name": name, "status": status, "subtitle": preview(name) if status == "ready" else subtitle,
            "count": badge(name), "online": backend.active_label(name) == "Online", "group": name in state.GROUPS,
            "blocked": backend.is_blocked(name), "pinned": backend.pin_place(name) is not None,
            "muted": backend.muted_until(name) is not None, "picture": backend.picture_version(name)})
    return found


def check_unread(reading):
    """What to notify you about: new invites, and chats with new messages except the one you're looking at."""
    news = []
    invites = {state.CHAT_IDS[name] for name, status in state.STATUS.items() if status == "invite" and name in state.CHAT_IDS}
    known, view.invites = view.invites, invites
    old = view.unread, known
    counts = {state.CHAT_IDS[name]: count for name, count in state.UNREAD.items() if name in state.CHAT_IDS}
    before, view.unread = view.unread, counts
    for name, chat_id in list(state.CHAT_IDS.items()):
        if known is not None and chat_id in invites - known:
            news.append(news_entry(name, [(None, invite_text(name))]))
        if before is None:  # just opened, so these aren't new
            continue
        new, ringing = counts.get(chat_id, 0) - before.get(chat_id, 0), state.CALLS.get(name)
        if new == 1 and ringing and ringing["ringing"]:
            continue  # it's the line saying they started a call, and there's a notification for that already
        if new > 0 and chat_id != reading and state.STATUS[name] == "ready" and backend.muted_until(name) is None:
            lines = new_lines(name, new)
            if lines:
                news.append(news_entry(name, lines))
    if old != (view.unread, view.invites):
        save_seen()
    return news


def news_entry(name, lines, **more):
    """What a notification needs. lines is [(who wrote it, or None, text)]."""
    chat_id = state.CHAT_IDS[name]
    return {"chat": chat_id, "title": name, "lines": lines, "group": name in state.GROUPS,
            "picture": f"chat/{chat_id}" if backend.picture(name) else None, **more}


# What you've already been told about is saved, because Android closes the app whenever it likes

def _seen_file():
    return backend.DATA / "notified.json"


def save_seen():
    from backend import storage
    try:
        backend.write_private(_seen_file(), json.dumps({storage.key_name(state.MY_ID): {
            "unread": view.unread, "invites": sorted(view.invites or ()), "ringing": view.ringing}}))
    except OSError as error:
        print(f"Couldn't save what you've been told about: {error}")


def load_seen():
    from backend import storage
    try:
        saved = json.loads(_seen_file().read_text())[storage.key_name(state.MY_ID)]
        view.unread, view.invites, view.ringing = dict(saved["unread"]), set(saved["invites"]), saved["ringing"]
    except (OSError, ValueError, KeyError, TypeError):
        pass  # this is the first time


@function
def check():
    """For when the app is closed. Looks for anything new, and returns what to show notifications about. "call" is one
    that's ringing, and "over" is whether the one from before stopped."""
    nothing = {"news": [], "call": None, "over": False}
    backend.set_away(True)  # this doesn't count as being online
    if state.TOKEN is None:
        if not backend.resume_session():
            return nothing
    else:
        error = backend.sync()
        if error == "Not logged in":
            backend.logout()
            forget_everything()
        if error:
            return nothing
    if view.unread is None:
        load_seen()
    news, before = check_unread(None), view.ringing
    call_now = next((c for c in calls() if c["ringing"] and c["ready"] and c["safe"] and not c["quiet"]), None)
    view.ringing = call_now and {"id": call_now["id"], "chat": call_now["chat"]}
    fresh, over = None, bool(before) and before != view.ringing
    if call_now and before != view.ringing:
        text = f"{call_now['caller_name']} is calling" if call_now["group"] else "Incoming call"
        fresh = news_entry(call_now["name"], [(None, text)])
    if over:
        name = name_of(before["chat"])
        answered = any(c["id"] == before["id"] and state.MY_ID in c["people"] for c in calls())  # on another device
        if name and not answered:
            news.append(news_entry(name, [(None, "Missed call")]))
    if before != view.ringing:
        save_seen()
    return {"news": news, "call": fresh, "over": over} if state.CLIENT["notifications"] else {**nothing, "over": over}


@job
def away(on):
    backend.set_away(on)


@function
def set_push(token):
    """Tells the server how to wake this phone up. The phone can also call this while the app is closed."""
    if token and (state.TOKEN or backend.resume_session()):
        return backend.set_push_token(token)
    return None


def new_lines(name, new):
    """Their newest messages and reactions, up to three. Empty if there's only something like a call ending."""
    messages = backend.get_messages(name)
    if messages is None:
        return [(None, "Sent you a message")]
    save_preview(name, messages)
    new -= sum(view.quiet[state.CHAT_IDS[name]][-new:])
    if new <= 0:
        return []
    if not state.CLIENT["message_text"]:
        return [(None, "New message" if new == 1 else f"{new} new messages")]
    theirs = [(m["at"], 0, i, m["sender"], m["text"]) for i, m in enumerate(messages)
              if not m["mine"] and not m["deleted"] and not m["quiet"]]
    theirs += [(when, 1, number, None, text) for when, number, mine, text in backend.reaction_events(messages) if not mine]
    theirs.sort(key=lambda entry: entry[:3])
    return [(who, " ".join(text.split())[:300]) for *_, who, text in theirs[-min(new, 3):]] or [(None, "Sent you a message")]


def _preview_key(name):
    """Changes whenever the chat's preview might need loading again."""
    return state.ACTIVITY[name][0], state.UNREAD.get(name, 0), state.CHANGES.get(name, 0)


def save_preview(name, messages):
    text = "No messages yet"
    newest = next((m for m in reversed(messages) if not m["deleted"]), None)
    if newest:
        text = " ".join(newest["text"].split())
        if (newest["mine"] or newest["sender"]) and not newest["event"]:
            text = f"{newest['sender'] or 'You'}: {text}"
        reactions = backend.reaction_events(messages)
        if reactions and reactions[-1][0] >= newest["at"]:  # someone reacted after it
            text = " ".join(reactions[-1][3].split())
    view.previews[state.CHAT_IDS[name]] = _preview_key(name), text[:300]
    view.quiet[state.CHAT_IDS[name]] = [m["quiet"] for m in messages if not m["mine"] and not m["deleted"]]


def badge(name):
    unread = state.UNREAD.get(name, 0)
    return max(unread - sum(view.quiet.get(state.CHAT_IDS[name], [])[-unread:]), 0) if unread else 0


def preview(name):
    last, saved = state.ACTIVITY[name][0], view.previews.get(state.CHAT_IDS[name])
    if saved and saved[0] == _preview_key(name):
        return saved[1]
    if not last:
        return "No messages yet"
    messages = backend.get_messages(name)
    if messages is None:  # couldn't load, so try again on the next refresh
        return saved[1] if saved else backend.last_seen_label(last)
    save_preview(name, messages)
    return view.previews[state.CHAT_IDS[name]][1]


def invite_text(name):
    group = state.GROUPS.get(name)
    if not group:
        return f"{name} invited you to chat"
    owner = next((p["name"] for p in group["people"] if p["id"] == group["owner"]), "Someone")
    return f"{owner} invited you to a group"


def open_chat(chat_id, looking, have):
    name = name_of(chat_id) if chat_id else None
    if not name:
        return None
    status, messages = state.STATUS[name], backend.get_messages(name)
    receipt, shown = None, None
    if messages is not None:
        if status == "ready":
            save_preview(name, messages)
        receipt = backend.receipt(name, messages)
        if looking and messages and status == "ready":
            backend.mark_read(name, len(messages), max((r["number"] for m in messages for r in m["reacted"]), default=0))
            if view.unread and not state.UNREAD.get(name):
                view.unread[chat_id] = 0  # so the very next message still notifies
        visible = [m for m in messages if not m["deleted"]]
        if (chat_id, visible) != view.shown[:2]:
            view.shown = chat_id, visible, view.shown[2] + 1
        if have != view.shown[2]:
            shown = [for_screen(chat_id, m) for m in visible]
    problem, label, verified = backend.warning(name), backend.active_label(name), backend.verification(name)
    if not problem and verified == "verified":
        label = f"Verified · {label}" if label else "Verified"
    group, number = state.GROUPS.get(name), backend.safety_number(name)
    muted, people = backend.mute_label(name), state.MEMBERS.get(name)
    return {"id": chat_id, "name": name, "status": status, "group": bool(group), "label": label, "problem": problem,
            "messages": shown, "number": view.shown[2], "receipt": receipt,
            "picture": backend.picture_version(name), "invite": invite_text(name) if status == "invite" else None,
            "faces": {p["id"]: backend.person_picture(p["id"])[0] for p in group["people"]} if group else {},
            "info": {
                "safety": number, "verified": verified, "synced": backend.key_synced(name), "muted": muted,
                "pinned": backend.pin_place(name) is not None, "blocked": backend.is_blocked(name),
                "inside": status in ("ready", "nokey", "old") or bool(group and group["state"] == "joined"),
                "mine": bool(group) and group["owner"] == state.MY_ID, "person": people[0] if people and not group else None},
            "people": [{"id": p["id"], "name": p["name"], "state": p["state"], "owner": p["id"] == group["owner"],
                        "you": p["id"] == state.MY_ID} for p in group["people"]] if group else []}


def for_screen(chat_id, message):
    """A message with what the screen needs to know about what's attached."""
    from utils import file_kinds
    found = {name: message[name] for name in ("id", "locked", "sender_id", "mine", "text", "sender", "event", "reply_to",
                                              "reactions", "at", "edited", "time")}
    found["day"] = backend.last_seen_label(message["at"])
    found["image"] = found["file"] = None
    if message["image"]:
        found["image"] = {name: message["image"][name] for name in ("width", "height", "expired")}
    if message["file"]:
        found["file"] = {"name": message["file"]["name"], "size": file_kinds.file_size(message["file"]["size"]),
                         "expired": message["file"]["expired"], "kind": file_kinds.file_kind(message["file"])}
    return found


# ---------- messages ----------

@function
def send(chat_id, text, reply_to):
    return with_chat(chat_id, lambda name: backend.send_message(text, name, reply_to))


@function
def edit(chat_id, message_id, text, reply_to):
    return with_chat(chat_id, lambda name: backend.edit_message(message_id, text, name, reply_to))


@function
def delete_message(chat_id, message_id):
    global last_file
    error = with_chat(chat_id, lambda name: backend.delete_message(message_id, name))
    if not error:
        media.pop(f"{chat_id}/{message_id}", None)
        if last_file[0] == f"{chat_id}/{message_id}":
            last_file = None, None
    return error


@function
def react(chat_id, message_id, emoji):
    return with_chat(chat_id, lambda name: backend.react(message_id, emoji, name))


@job
def emojis():
    from utils.emojis import EMOJIS
    return EMOJIS


@job
def is_emoji(text):
    from utils.emojis import is_emoji as check
    return check(text)


# ---------- photos and files ----------

def picture_size(data):
    """(width, height) of a PNG or JPEG, or None. Checked before showing one, because a small file can claim to be
    enormous."""
    try:
        if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        if data.startswith(b"\xff\xd8"):
            at = 2
            while data[at] == 0xFF:
                kind, length = data[at + 1], int.from_bytes(data[at + 2:at + 4], "big")
                if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                    return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
                at += 2 + length
    except IndexError:
        pass
    return None


def turned(data):
    """Whether only a JPEG's metadata says which way up it goes."""
    try:
        at = 2
        while data.startswith(b"\xff\xd8") and data[at] == 0xFF and data[at + 1] != 0xDA:
            length = int.from_bytes(data[at + 2:at + 4], "big")
            part = data[at + 4:at + 2 + length]
            if data[at + 1] == 0xE1 and part.startswith(b"Exif\0\0"):
                tiff = part[6:]
                order = "little" if tiff[:2] == b"II" else "big"
                place = int.from_bytes(tiff[4:8], order)
                for i in range(int.from_bytes(tiff[place:place + 2], order)):
                    entry = tiff[place + 2 + i * 12:place + 14 + i * 12]
                    if int.from_bytes(entry[:2], order) == 0x112:
                        return int.from_bytes(entry[8:10], order) not in (0, 1)
            at += 2 + length
    except IndexError:
        pass
    return False


def _details(chat_id, message_id):
    """What the message said about its photo or file."""
    loaded = state.LOADED.get(chat_id) or {}
    message = next((m for m in loaded.get("messages") or [] if m["id"] == message_id), None)
    return message and (message["image"] or message["file"]), bool(message and message["image"])


@job
def load(chat_id, message_id):
    """Downloads and decrypts a photo or file. Returns None if it couldn't, otherwise what can be done with it. Its
    data is at /media/file/<chat ID>/<message ID>."""
    global last_file
    from utils import file_kinds
    place = f"{chat_id}/{message_id}"
    details, photo = _details(chat_id, message_id)
    data = media.get(place) or (last_file[1] if last_file[0] == place else None)
    if not data:
        data = details and backend.load_image(chat_id, message_id, details)
        if not data:
            return None
        if photo:
            media[place] = data
        else:
            last_file = place, data
    if photo or place in media:
        size = picture_size(data)
        return {"photo": bool(size) and 0 < min(size) and max(size) <= 4096, "ending": "png" if data[:1] == b"\x89" else "jpg"}
    kind, text = file_kinds.file_kind(details) if details else None, None
    if kind == "text":
        text = file_kinds.decode_text(data) if len(data) <= file_kinds.MAX_TEXT_BYTES else None
    elif kind and not file_kinds.is_media(data, backend.extension(details["name"])):
        kind = "fake"
    return {"kind": kind, "text": text}


@job
def is_code(name):
    from utils.file_kinds import CODE_NAMES, PROSE
    return backend.extension(name) not in PROSE or name.lower() in CODE_NAMES


@job
def color(text, name):
    """The parts of each line that have a color, or None."""
    from utils.highlight import color_lines
    return color_lines(text, name) if len(text) <= MAX_COLORED else None


def add_upload(name, data):
    """The phone calls this with what you picked. Returns its token."""
    token = os.urandom(8).hex()
    uploads[token] = [backend.safe_name(name), bytes(data), None]
    return token


@job
def add_photo(name, data):
    """A photo you just took with the app's own camera."""
    return add_upload(name, base64.b64decode(data))


@job
def prepare(token):
    """Gets a picked file ready. A photo's metadata is taken out by the screen, which then uses set_stripped()."""
    from utils import file_kinds
    name, data, _ = uploads[token]
    if not data:
        return {"error": "That file is empty"}
    fits = len(data) <= state.MAX_FILE_BYTES
    answer = {"error": None, "size": file_kinds.file_size(len(data)), "fits": fits, "stripped": False, "photo": False,
              "limit": min(4_000_000, state.MAX_FILE_BYTES)}
    if backend.extension(name) in file_kinds.PHOTOS:
        size = picture_size(data)
        # An untouched one is only sent as a photo if other apps could show it like that
        return {**answer, "photo": True, "untouched": bool(size) and max(size) <= 4096 and len(data) <= 4_000_000 and not turned(data)
                and size}
    return {**answer, **_strip(token)}


@job
def prepare_as_file(token):
    """For something that's only named like a photo."""
    return _strip(token)


def _strip(token):
    from utils import file_kinds
    from utils.metadata import strip_file
    name, data, _ = uploads[token]
    if len(data) > state.MAX_FILE_BYTES:
        return {"error": f"Files must be {file_kinds.file_size(state.MAX_FILE_BYTES)} or smaller"}
    cleaned, sure = strip_file(data, name)
    if sure:
        uploads[token][2] = cleaned
    return {"stripped": sure, "photo": False}


@job
def set_stripped(token, data):
    uploads[token][2] = base64.b64decode(data)


@job
def drop_upload(token):
    uploads.pop(token, None)


@job
def send_upload(token, chat_id, reply_to, strip, size):
    """size is (width, height) for a photo. Returns None, or a message to show."""
    name, original, stripped = uploads.pop(token)
    data = stripped if strip else original
    sending["done"] = 0
    if size:
        return backend.send_image(data, *size, chat_id, reply_to, strip)
    return backend.send_file(data, name, chat_id, lambda done: sending.update(done=done), reply_to)


@job
def progress():
    return sending["done"]


def get_media(path):
    """The bytes at /media/<path>, or None."""
    kind, _, rest = path.partition("/")
    if kind == "person":
        return state.AVATARS.get(rest, (None, None))[1]
    if kind == "chat":
        name = name_of(rest)
        return backend.picture(name) if name else None
    if kind == "upload":
        return uploads.get(rest, (None, None))[1]
    if kind == "file":
        return media.get(rest) or (last_file[1] if last_file[0] == rest else None)
    return None


@function
def set_picture(chat_id, data):
    """Your profile photo, or a group's photo if there's a chat ID."""
    png = base64.b64decode(data)
    return with_chat(chat_id, lambda name: backend.set_group_picture(name, png)) if chat_id else backend.set_picture(png)


# ---------- chats ----------

@function
def invite(username, sync_key):
    error = backend.invite(username, sync_key)
    return {"error": error, "chat": next((i for name, i in state.CHAT_IDS.items() if name.lower() == username.lower()), None)}


@function
def create_group(name, sync_key):
    chat_id, error = backend.create_group(name, sync_key)
    return {"error": error, "chat": chat_id}


@function
def accept(chat_id):
    return with_chat(chat_id, backend.accept)


@function
def decline(chat_id):
    return with_chat(chat_id, backend.decline)


@function
def delete_chat(chat_id):
    return with_chat(chat_id, backend.delete_chat)


@function
def leave_group(chat_id):
    return with_chat(chat_id, backend.leave_group)


@function
def add_member(chat_id, username):
    return with_chat(chat_id, backend.add_to_group, username)


@function
def remove_member(chat_id, user_id):
    return with_chat(chat_id, backend.remove_from_group, user_id)


@function
def set_blocked(user_id, on):
    return backend.set_blocked(user_id, on)


@function
def set_pinned(chat_id, on):
    return with_chat(chat_id, backend.set_pinned, on)


@function
def mute(chat_id, seconds):
    """seconds is None until you turn it off, or 0 to unmute."""
    if seconds == 0:
        return with_chat(chat_id, backend.unmute)
    return with_chat(chat_id, backend.mute, math.inf if seconds is None else seconds)


@function
def set_verified(chat_id, on):
    return with_chat(chat_id, backend.set_verified, on)


@function
def set_key_synced(chat_id, on):
    return with_chat(chat_id, backend.set_key_synced, on)


# ---------- keys ----------

def _with_code(key):
    from utils import qr
    return key and {"key": key, "code": ["".join("1" if dark else "0" for dark in row) for row in qr.make(key)]}


@function
def chat_key(chat_id):
    name = name_of(chat_id)
    return _with_code(backend.encryption_key(name)) if name else None


@function
def account_key():
    return _with_code(backend.account_key())


@function
def submit_key(chat_id, key):
    """Either key works here, so this tries the one that opens everything first."""
    error = backend.unlock_account(key) if state.VAULT_STATE == "locked" else "Locked"
    return with_chat(chat_id, backend.add_key, key) if error else None


@function
def unlock(key):
    return backend.unlock_account(key)


@function
def new_account_key():
    return backend.new_account_key()


# ---------- settings ----------

@function
def set_client(name, value):
    return backend.set_client_setting(name, value)


@function
def set_privacy(name, on):
    return {"error": backend.set_privacy(name, on), "privacy": state.PRIVACY}


@function
def devices():
    found, error = backend.get_devices()
    return {"devices": found, "error": error}


@function
def log_out_device(device_id):
    return backend.log_out_device(device_id)


@function
def log_out_others():
    return backend.reset_token()


@function
def change_username(name, password):
    return backend.change_username(name, password)


@function
def change_password(current, new):
    return backend.change_password(current, new)


@function
def delete_account(password):
    return backend.delete_account(password)


@function
def blocked():
    return sorted(state.BLOCKED.items(), key=lambda user: user[1].lower())


@function
def account_info():
    found, _ = backend.get_devices()
    return {"Username": state.USERNAME, "User ID": state.MY_ID, "Chats": len(state.CHAT_IDS) - len(state.GROUPS),
            "Groups": len(state.GROUPS), "Devices": "Unknown" if found is None else len(found),
            "Blocked users": len(state.BLOCKED)}


@function
def client_info():
    import platform
    device, _, system = backend.device_name().rpartition(" (")
    return {"Device": device or "Unknown", "System": system.rstrip(")"), "Python": platform.python_version()}


@function
def server_info():
    from utils.file_kinds import file_size
    days = state.FILE_DAYS

    def limit(name, text):
        return text.format(state.LIMITS.get(name, "Unknown"))

    return {"Address": state.SERVER, "Server version": state.SERVER_VERSION,
            "Connection": "Encrypted (HTTPS)" if state.SERVER.startswith("https://") else "Not encrypted (HTTP)",
            "Message limit": f"{state.MAX_MESSAGE_LENGTH:,} characters", "File size limit": file_size(state.MAX_FILE_BYTES),
            "File storage time": f"{days} day{'' if days == 1 else 's'}" if days else "Forever",
            "Group size limit": limit("group_members", "{} people"), "Speakers per call": limit("speakers", "{} at once"),
            "Streams per call": limit("streams", "{} at once"), "Stream bitrate": limit("stream_megabits", "Up to {} Mbps"),
            "Stream frame rate": limit("stream_fps", "Up to {} FPS")}


@function
def details(chat_id):
    """What the open chat's pages show, for any chat."""
    return open_chat(chat_id, False, -1)


# ---------- calls ----------
# The screens handle the sound, but the keys are made here, in the same way as in the desktop app's media/voice.py

def calls():
    return [{"id": c["id"], "chat": state.CHAT_IDS[name], "name": name, "caller": c["caller"], "people": c["people"],
             "ringing": bool(c["ringing"]), "group": name in state.GROUPS, "ready": state.STATUS.get(name) == "ready",
             "safe": bool(c["ringing"]) and backend.call_secret(state.CHAT_IDS[name], c) is not None,  # so the server can't make things up
             "quiet": backend.muted_until(name) is not None or not state.CLIENT["notifications"],
             "caller_name": state.NAMES.get(c["caller"], "Someone")} for name, c in state.CALLS.items()]


@function
def start_call(chat_id):
    name = name_of(chat_id)
    if not name:
        return {"error": "This chat is gone"}
    found, error = backend.start_call(name)
    return {"error": error} if error else join_call(chat_id, found)


@function
def join_call(chat_id, found=None):
    """Gets ready to join. Returns what the screen needs to connect, or {"unsafe": True}."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    name = name_of(chat_id)
    found = found or state.CALLS.get(name)
    if not found:
        return {"error": "That call already ended"}
    secret = backend.call_secret(chat_id, found)
    if secret is None:
        return {"error": None, "unsafe": True}
    private = X25519PrivateKey.generate()
    call.clear()
    call.update(id=found["id"], secret=secret, group=name in state.GROUPS, private=private,
                session=private.public_key().public_bytes_raw())
    people = state.MEMBERS.get(name, [])
    return {"error": None, "id": found["id"], "caller": found["caller"], "group": call["group"], "name": name,
            "session": base64.b64encode(call["session"]).decode(),
            "names": {person: state.NAMES.get(person, "Someone") if call["group"] else name for person in people},
            "volumes": {person: backend.call_volume(person) for person in people}}


def _call_key(secret, user_id, salt, label=""):
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    key = HKDF(SHA256(), 32, salt=salt, info=f"Derek Chat call:{call['id']}:{user_id}{label}".encode()).derive(secret)
    return base64.b64encode(key).decode()


@job
def gather(sessions):
    """The keys for one list of the people in the call. sessions is {user ID: session}. None if it can't be right."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
    sessions = {user_id: base64.b64decode(session) for user_id, session in sessions.items()}
    if not call or sessions.get(state.MY_ID) != call["session"] or any(len(s) != 32 for s in sessions.values()) or (
            not call["group"] and len(sessions) > 2):
        return None
    secret = call["secret"]
    if not call["group"] and len(sessions) == 2:
        other, = (session for user_id, session in sessions.items() if user_id != state.MY_ID)
        try:
            secret += call["private"].exchange(X25519PublicKey.from_public_bytes(other))
        except ValueError:
            return None
    people = b"".join(user_id.encode() + session for user_id, session in sorted(sessions.items()))
    salt = hashlib.sha256(b"Derek Chat people:" + call["id"].encode() + b":" + people).digest()
    return {"tag": base64.b64encode(salt[:8]).decode(),
            "keys": {user_id: _call_key(secret, user_id, salt) for user_id in sessions},
            "names": {user_id: state.NAMES.get(user_id) for user_id in sessions}}


@job
def stream_key(user_id, session):
    """The key for someone's camera or screen, or your own."""
    return _call_key(call["secret"], user_id, base64.b64decode(session), ":screen") if call else None


@job
def call_line(chat_id, kind):
    backend.send_call_line(chat_id, kind)


@job
def decline_call(call_id):
    backend.decline_call(call_id)


@function
def set_call_volumes(volumes):
    backend.set_call_volumes(volumes)

