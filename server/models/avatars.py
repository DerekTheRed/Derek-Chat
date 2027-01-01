import hashlib
import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

DB = Path(__file__).parent.parent / "avatars.db"


def _run(sql, args=()):
    with closing(sqlite3.connect(DB)) as db, db:
        return db.execute(sql, args).fetchone()


def init_avatar_table():
    _run("CREATE TABLE IF NOT EXISTS avatars (user_id INTEGER PRIMARY KEY, version TEXT, image BLOB)")


def make_avatar(data):
    """Turns an uploaded PNG into a clean 256x256 one, cropped to a square.
    Raises ValueError if it isn't a usable picture."""
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as upload:
            if max(upload.size) > 4096:  # checked before the pixels are unpacked
                raise ValueError("Too large")
            square = ImageOps.fit(upload.convert("RGBA"), (256, 256), Image.Resampling.LANCZOS)
    except Exception as error:  # broken files fail in many different ways
        raise ValueError("Bad picture") from error
    square.info.clear()  # nothing from the upload is kept except the pixels
    output = BytesIO()
    square.save(output, "PNG")
    return output.getvalue()


def set_avatar(user_id, image):
    _run("INSERT OR REPLACE INTO avatars VALUES (?, ?, ?)",
         (user_id, hashlib.sha256(image).hexdigest(), image))


def get_avatar(user_id):
    row = _run("SELECT image FROM avatars WHERE user_id = ?", (user_id,))
    return row[0] if row else None


def get_avatar_version(user_id):
    """Changes whenever the picture does, so apps know when to download it again."""
    row = _run("SELECT version FROM avatars WHERE user_id = ?", (user_id,))
    return row[0] if row else None


def delete_avatar(user_id):
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("PRAGMA secure_delete = ON")  # overwrites the old data in the file too
        db.execute("DELETE FROM avatars WHERE user_id = ?", (user_id,))