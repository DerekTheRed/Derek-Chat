"""Profile pictures."""
import hashlib
from io import BytesIO

from PIL import Image, ImageOps

from database import reading, writing


def make_avatar(data):
    """Turns an uploaded PNG into a clean 256x256 one, cropped to a square.
    Returns None if it isn't a usable picture."""
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as upload:
            if max(upload.size) > 4096:  # checked before the pixels are unpacked
                return None
            square = ImageOps.fit(upload.convert("RGBA"), (256, 256), Image.Resampling.LANCZOS)
    except Exception:  # broken files fail in many different ways
        return None
    square.info.clear()  # nothing from the upload is kept except the pixels
    output = BytesIO()
    square.save(output, "PNG")
    return output.getvalue()


def set_avatar(user_id, image):
    with writing() as conn:
        conn.execute("INSERT OR REPLACE INTO avatars VALUES (?, ?, ?)", (user_id, hashlib.sha256(image).hexdigest(), image))


def get_avatar(user_id):
    with reading() as conn:
        row = conn.execute("SELECT image FROM avatars WHERE user_id = ?", (user_id,)).fetchone()
    return row[0] if row else None


def get_avatar_version(user_id):
    """Changes whenever the picture does, so apps know when to download it again."""
    with reading() as conn:
        row = conn.execute("SELECT version FROM avatars WHERE user_id = ?", (user_id,)).fetchone()
    return row[0] if row else None
