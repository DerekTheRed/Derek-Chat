"""Profile pictures and group photos."""
import base64

from cryptography.exceptions import InvalidTag

from . import chats, encryption, network, state, storage


def _small_png(image):
    """The picture, or None if it's anything but an ordinary small PNG. Checked before drawing it, because someone
    else made it."""
    size = [int.from_bytes(image[i:i + 4], "big") for i in (16, 20)]
    good = image.startswith(b"\x89PNG\r\n\x1a\n") and image[12:16] == b"IHDR" and all(0 < n <= 512 for n in size)
    return image if good and len(image) < 2_000_000 else None


def update_picture(user_id, version):
    if version is None:
        state.AVATARS.pop(user_id, None)
    elif state.AVATARS.get(user_id, (None,))[0] != version:
        try:
            image = base64.b64decode(network.api(f"/users/{user_id}/avatar")["image"])
            state.AVATARS[user_id] = (version, _small_png(image))
        except (OSError, ValueError, KeyError, TypeError):
            pass  # tries again on the next sync


def update_group_pictures(people):
    """Downloads a few at a time, so opening a big group doesn't freeze the app."""
    new = [p for p in people if p.get("avatar") and state.AVATARS.get(p["id"], (None,))[0] != p["avatar"]]
    for person in new[:3]:
        update_picture(person["id"], person["avatar"])


def person_picture(user_id):
    """Someone's (picture version, picture) by their ID, or (None, None)."""
    return state.AVATARS.get(user_id, (None, None))


def _picture_entry(name):
    if name in state.GROUPS:
        return state.GROUP_PICTURES.get(state.CHAT_IDS.get(name), (None, None))
    user_id = state.MY_ID if name == state.USERNAME else next(iter(state.MEMBERS.get(name, [])), None)
    return state.AVATARS.get(user_id, (None, None))


def picture_version(name):
    return _picture_entry(name)[0]


def picture(name):
    """The person's profile picture, or None."""
    return _picture_entry(name)[1]


def set_picture(png):
    """Uploads your profile picture. Returns None, or a message to show."""
    try:
        network.api("/me/avatar", {"image": storage.to_base64(png)}, method="PUT")
    except OSError as error:
        return network.error_text(error)
    return chats.sync()


def update_group_photo(chat_id, version):
    if version is None:
        state.GROUP_PICTURES.pop(chat_id, None)
    elif state.GROUP_PICTURES.get(chat_id, (None,))[0] != version:
        try:
            details = network.api(f"/groups/{chat_id}/picture")
            image = encryption.unseal(None, base64.b64decode(details["image"]), chat_id, details["user_id"], encryption.GROUP_PHOTO)
            state.GROUP_PICTURES[chat_id] = details["version"], _small_png(image)
        except InvalidTag:
            state.GROUP_PICTURES[chat_id] = version, None  # damaged, so there's no point trying again
        except (OSError, ValueError, KeyError, TypeError):
            pass  # tries again on the next sync


def set_group_picture(chat, png):
    """Changes the group's photo for everyone. Returns None, or a message to show."""
    chat_id = state.CHAT_IDS[chat]
    if not encryption.ready(chat_id):
        return "This device doesn't have this chat's key"
    try:
        network.api(f"/groups/{chat_id}/picture", {"image": storage.to_base64(encryption.seal(png, chat_id, encryption.GROUP_PHOTO))}, method="PUT")
    except OSError as error:
        return network.error_text(error)
    chats.sync()
    return None
