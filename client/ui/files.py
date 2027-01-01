"""What kind a file is, and getting it ready to send, show or save."""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtGui import QImage

import backend
from backend import extension
from paths import ROOT
from ui.images import encode_image, original_photo, prepare_photo
from ui.multimedia import QMediaPlayer
from utils import file_kinds
from utils.file_kinds import file_size, PHOTOS
from utils.metadata import strip_file


def read_upload(source, name):
    """Runs in the background. source is a path, or an image you pasted. Returns (size in bytes, how to send it
    as it is, how to send it without metadata). Those are (bytes, a photo's size or None), or None if it can't be."""
    data = encode_image(source, "PNG") if isinstance(source, QImage) else Path(source).read_bytes()
    if not data:
        raise ValueError("That file is empty")
    fits = len(data) <= backend.MAX_FILE_BYTES
    if extension(name) in PHOTOS:
        stripped = prepare_photo(data)
        if stripped:  # otherwise it isn't really a photo
            return len(data), (original_photo(data) or (data, None)) if fits else None, stripped
    if not fits:
        raise ValueError(f"Files must be {file_size(backend.MAX_FILE_BYTES)} or smaller")
    cleaned, sure = strip_file(data, name)
    return len(data), (data, None), (cleaned, None) if sure else None


def send_upload(upload, name, chat_id, progress, reply_to, stripped):
    """Runs in the background. upload comes from read_upload(). Returns None, or a message to show."""
    data, size = upload
    if size:
        return backend.send_image(data, *size, chat_id, reply_to, stripped)
    return backend.send_file(data, name, chat_id, progress, reply_to)


def save_place(name):
    """Where a file gets saved unless you choose somewhere else."""
    folder = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or str(Path.home())
    return str(Path(folder) / name)


def in_app_folder(path):
    """Files from other people can't go there, because the app would run some of them the next time it starts."""
    place = Path(path).resolve()
    return ROOT == place or ROOT in place.parents


def mark_downloaded(path):
    """Tells the system that a file came from someone else, so it warns you before running it, like after a download."""
    try:
        if sys.platform == "win32":
            with open(f"{path}:Zone.Identifier", "w") as mark:
                mark.write("[ZoneTransfer]\nZoneId=3\n")
        elif sys.platform == "darwin":
            subprocess.run(["/usr/bin/xattr", "-w", "com.apple.quarantine",
                            f"0081;{int(datetime.now().timestamp()):x};Derek Chat;", str(path)], timeout=5, capture_output=True)
    except (OSError, subprocess.SubprocessError) as error:  # some drives can't keep that
        print(f"Couldn't mark the file as downloaded: {error}")


def file_kind(file):
    """Like in file_kinds.py, but None for video and sound if there's nothing here to play it."""
    kind = file_kinds.file_kind(file)
    return kind if kind == "text" or QMediaPlayer else None


def color_code(text, name):
    """Runs in the background. Returns (lines, None), or (None, why it couldn't be colored). lines has a
    list with (start, length, color) for the parts of each line, or is None for plain text.
    highlight.py does it as a program of its own, so that a file made to be very slow to color can't
    freeze the app."""
    program = ROOT / "utils" / "highlight.py"
    if not program.exists():
        return None, "highlight.py is missing from the app's folder"
    try:
        found = subprocess.run([sys.executable, str(program), name], input=text.encode("utf-8", "replace"),
                               capture_output=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(found.stdout), None
    except subprocess.TimeoutExpired:
        return None, "it took too long"
    except (OSError, ValueError) as error:
        print(f"Couldn't color {name}: {error!r}")
        if not isinstance(error, OSError):
            print(found.stderr.decode(errors="replace"))
        return None, "something went wrong"
