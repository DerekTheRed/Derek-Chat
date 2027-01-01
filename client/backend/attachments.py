"""Photos and files."""
import base64
import hashlib
from urllib.error import HTTPError

from cryptography.exceptions import InvalidTag

from . import encryption, network, state, storage


def attachment(info, message):
    """Details of what's attached, as (photo, None) or (None, file). Raises an error if they make no sense."""
    size = info.get("size")
    if not (isinstance(info["hash"], str) and type(size) is int and 0 <= size < 2 ** 40):
        raise ValueError("Bad attachment")
    reply_to = info.get("reply_to")
    common = {"hash": info["hash"], "sender": message["sender_id"], "expired": bool(message.get("expired")),
              "reply_to": reply_to if storage.is_number(reply_to) else None, "size": size}
    if "name" in info:  # cleaned again here, because their app might not have
        return None, {"name": storage.safe_name(info["name"]), **common}
    width, height = info["width"], info["height"]
    if not (type(width) is type(height) is int and 0 < width <= 4096 and 0 < height <= 4096):
        raise ValueError("Bad photo")
    return {"width": width, "height": height, **common}, None


def _hide_size(data):
    """Rounds the size up by at most an eighth, so a file can't be recognised by its exact size."""
    size = max(len(data), 256)
    step = 2 ** max(0, size.bit_length() - 4)
    return data + bytes(-(-size // step) * step - len(data))


# The picture itself, its transparency, and how its colors and pixels are measured
PNG_PARTS = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"pHYs", b"sBIT", b"bKGD"}


def remove_extras(data):
    """Takes everything besides the picture out of a finished PNG or JPEG. Whatever made it can add things of its own,
    like a color profile, and newer phones and versions of Qt do. Damaged ones come back as they are."""
    try:
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            kept, position = [data[:8]], 8
            while position < len(data):
                end = position + int.from_bytes(data[position:position + 4], "big") + 12
                kind = data[position + 4:position + 8]
                if end > len(data):
                    return data
                if kind in PNG_PARTS:
                    kept.append(data[position:end])
                position = end
                if kind == b"IEND":
                    return b"".join(kept)  # leaves out anything after the end
        elif data.startswith(b"\xff\xd8"):
            kept, position = [data[:2]], 2
            while data[position] == 0xFF:
                kind = data[position + 1]
                if kind == 0xFF:  # padding
                    position += 1
                    continue
                if kind == 0xDA:  # the picture starts here, and goes on until the first end marker
                    end = data.find(b"\xff\xd9", position)
                    return data if end < 0 else b"".join([*kept, data[position:end + 2]])
                end = position + 2 + int.from_bytes(data[position + 2:position + 4], "big")
                if not (0xE1 <= kind <= 0xEF or kind == 0xFE):  # EXIF, location, profiles and comments
                    kept.append(data[position:end])
                position = end
    except IndexError:
        pass
    return data


def has_metadata(data):
    """Checks a finished PNG or JPEG for anything besides the picture. A last check before sending."""
    try:
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            position = 8
            while position < len(data):
                size, kind = int.from_bytes(data[position:position + 4], "big"), data[position + 4:position + 8]
                if kind not in PNG_PARTS:
                    return True
                position += size + 12
                if kind == b"IEND":
                    return position != len(data)  # something hidden after the end
            return True
        if data.startswith(b"\xff\xd8"):
            position = 2
            while data[position] == 0xFF:
                kind = data[position + 1]
                if kind == 0xDA:  # the picture starts here
                    return not data.endswith(b"\xff\xd9")
                if 0xE1 <= kind <= 0xEF or kind == 0xFE:  # EXIF, location, profiles and comments
                    return True
                position += 2 + int.from_bytes(data[position + 2:position + 4], "big")
    except IndexError:
        pass
    return True  # anything unexpected isn't sent


def send_image(data, width, height, chat_id, reply_to=None, stripped=True):
    """Encrypts a photo and sends it. stripped is False if you chose to leave its metadata in.
    Returns None, or a message to show. Safe to run in a thread."""
    if not encryption.ready(chat_id):
        return "This device doesn't have this chat's key"
    if stripped:
        data = remove_extras(data)
    if stripped and has_metadata(data):
        return "The photo wasn't sent because its metadata couldn't be removed"
    return _send_attachment(data, {"width": width, "height": height, "reply_to": reply_to},
                            chat_id, lambda done: None)


def send_file(data, name, chat_id, progress, reply_to=None):
    """Encrypts any file and sends it, with its name. progress is called with 0 to 1.
    Returns None, or a message to show. Safe to run in a thread."""
    if not encryption.ready(chat_id):
        return "This device doesn't have this chat's key"
    return _send_attachment(data, {"name": storage.safe_name(name), "reply_to": reply_to},
                            chat_id, progress)


def _send_attachment(data, info, chat_id, progress):
    try:
        sealed = encryption.seal(_hide_size(data), chat_id, encryption.IMAGE)
        # The fingerprint goes inside the encrypted message, so the server can't swap photos around
        info = encryption.pack({**info, "size": len(data), "hash": hashlib.sha256(sealed).hexdigest()})
        network.api(f"/chats/{chat_id}/images", {"ciphertext": storage.to_base64(encryption.seal(info, chat_id, encryption.IMAGE_INFO)),
                                          "image": storage.to_base64(sealed)}, timeout=60, progress=progress)
    except OSError as error:
        if isinstance(error, HTTPError) and error.code in (413, 422):
            return "That file is too large for this server"
        return network.error_text(error)
    except ValueError:
        return "Couldn't encrypt that. Try again in a moment."
    return None


def load_image(chat_id, message_id, image):
    """Downloads and decrypts a photo or file. Returns its bytes, or None. Safe to run in a thread."""
    try:
        sealed = base64.b64decode(network.api(f"/chats/{chat_id}/images/{message_id}", timeout=60)["image"])
        if hashlib.sha256(sealed).hexdigest() != image["hash"]:
            return None
        data = encryption.unseal(state.KEYS[chat_id], sealed, chat_id, image["sender"], encryption.IMAGE)
        return data[:image["size"]]  # the rest is only there to hide how big it is
    except (OSError, KeyError, ValueError, TypeError, InvalidTag):
        return None
