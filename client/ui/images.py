"""Loading, shrinking and drawing pictures."""
from functools import lru_cache

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QImageIOHandler, QImageReader, QPainter, QPainterPath, QPixmap

import backend
from ui.style import ICON
from utils import qr
from utils.metadata import strip_metadata

MAX_PHOTO_SIDE = 1600  # pixels. Bigger photos are shrunk before they're sent
MAX_PHOTO_BYTES = 4_000_000  # or the server's file limit, if that's smaller


def profile_photo(name):
    """The whole square photo, which is null if there isn't one."""
    photo, uploaded = QPixmap(), backend.picture(name)
    if uploaded:
        photo.loadFromData(uploaded, "PNG")
    return photo


def avatar(name, person=None):
    """Round profile picture, or a silhouette if there isn't one.
    Give a user ID as person for someone in a group, who you might not have a chat with."""
    data = backend.person_picture(person)[1] if person else backend.picture(name)
    return _round_picture(data, not person and name in backend.GROUPS)


@lru_cache(maxsize=500)  # the sidebar asks for these every few seconds
def _round_picture(data, group):
    """data is a PNG, or None for a silhouette. For a group that's two people."""
    pix = QPixmap(96, 96)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    circle = QPainterPath()
    circle.addEllipse(0, 0, 96, 96)
    p.setClipPath(circle)
    photo = QPixmap()
    if data and photo.loadFromData(data, "PNG"):
        photo = photo.scaled(96, 96, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawPixmap((96 - photo.width()) // 2, (96 - photo.height()) // 2, photo)
    elif group:  # two people, one behind the other
        p.fillRect(pix.rect(), QColor("#262626"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#525252"))
        p.drawEllipse(52, 22, 26, 26)
        p.drawEllipse(42, 54, 48, 60)
        p.setBrush(QColor("#737373"))
        p.drawEllipse(21, 28, 30, 30)
        p.drawEllipse(6, 64, 60, 60)
    else:
        p.fillRect(pix.rect(), QColor("#262626"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#737373"))
        p.drawEllipse(31, 18, 34, 34)
        p.drawEllipse(14, 60, 68, 64)
    p.end()
    icon = QIcon(pix)
    icon.addPixmap(pix, QIcon.Selected)
    return icon


def notice_picture():
    """What a server notice has where chats have a profile picture: the app's logo."""
    pix = QPixmap(96, 96)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#262626"))
    p.drawEllipse(0, 0, 96, 96)
    logo = QPixmap(str(ICON))
    if not logo.isNull():
        logo = logo.scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((96 - logo.width()) // 2, (96 - logo.height()) // 2, logo)
    p.end()
    icon = QIcon(pix)
    icon.addPixmap(pix, QIcon.Selected)
    return icon


def app_icon():
    """The window icon, shrunk to each size here because Windows does it roughly."""
    image, icon = QImage(str(ICON)), QIcon()
    if image.isNull():
        return icon
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        small = image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pix = QPixmap(size, size)  # always square, or it gets stretched
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.drawImage((size - small.width()) // 2, (size - small.height()) // 2, small)
        p.end()
        icon.addPixmap(pix)
    return icon


def encode_image(image, kind, quality=-1):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, kind, quality)
    return bytes(buffer.data())


def prepare_photo(data):
    """Removes a photo's metadata, then shrinks it. Returns (bytes, (width, height)) or None."""
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    stripped = strip_metadata(buffer)
    image = QImage()
    if not (stripped and image.loadFromData(stripped[0])):
        return None
    data = stripped[0]
    if max(image.width(), image.height()) > MAX_PHOTO_SIDE:
        image = image.scaled(MAX_PHOTO_SIDE, MAX_PHOTO_SIDE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        data = encode_image(image, "PNG")  # perfect quality, good for screenshots
    limit = min(MAX_PHOTO_BYTES, backend.MAX_FILE_BYTES)
    if len(data) > min(1_000_000, limit):  # JPEG is far smaller for photos, but can't be see-through
        image = image.convertToFormat(QImage.Format_RGB32)
        for quality in (88, 70, 50):
            data = encode_image(image, "JPEG", quality)
            if len(data) <= limit:
                break
    return (data, (image.width(), image.height())) if data else None


def original_photo(data):
    """An untouched photo as (bytes, (width, height)), or None if other apps couldn't show it like that.
    Then it's sent as a file instead."""
    image = decode_photo(data)
    if image.isNull() or len(data) > MAX_PHOTO_BYTES:
        return None
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    if QImageReader(buffer).transformation() != QImageIOHandler.TransformationNone:
        return None  # it's sideways, and only its metadata says so
    return data, (image.width(), image.height())


def decode_photo(data):
    """A received photo as an image, which is null if it isn't an ordinary PNG or JPEG."""
    kind = b"png" if data.startswith(b"\x89PNG") else b"jpeg" if data.startswith(b"\xff\xd8") else None
    if kind is None:
        return QImage()
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer, kind)
    size = reader.size()
    if not size.isValid() or max(size.width(), size.height()) > 4096:
        return QImage()
    return reader.read()


def photo_pixmap(image, width, height, ratio, radius=0):
    """Fits a photo in a space, sharp on high resolution screens, with rounded corners."""
    if image.width() > width * ratio or image.height() > height * ratio:
        image = image.scaled(round(width * ratio), round(height * ratio),
                             Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pix = QPixmap(image.size())
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(0, 0, pix.width(), pix.height(), radius * ratio, radius * ratio)
    p.setClipPath(shape)
    p.drawImage(0, 0, image)
    p.end()
    pix.setDevicePixelRatio(ratio)
    return pix


def qr_picture(text):
    """A QR code, with the white border that scanners need."""
    rows, scale, border = qr.make(text), 5, 4
    side = (len(rows) + border * 2) * scale
    pix = QPixmap(side, side)
    pix.fill(QColor("#ffffff"))
    p = QPainter(pix)
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            if dark:
                p.fillRect((x + border) * scale, (y + border) * scale, scale, scale, QColor("#000000"))
    p.end()
    return pix
