"""Removes hidden details (location, camera, dates, author) from files before they leave this computer."""
from pathlib import Path
from struct import error as StructError, unpack_from


def strip_metadata(path):
    """Returns (bytes, "jpg" or "png") holding only the picture itself, or None if it isn't an image.
    Images only: strip_file handles other file types."""
    from PySide6.QtCore import QBuffer, QIODevice  # here, because Android uses the rest of this without Qt
    from PySide6.QtGui import QColorSpace, QImage, QImageReader, QPainter

    reader = QImageReader(path)
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)  # turn phone photos upright before the rotation tag is dropped
    kind = "jpg" if bytes(reader.format()) in (b"jpg", b"jpeg") else "png"
    image = reader.read()
    if image.isNull():
        return None
    if image.colorSpace().isValid():  # keep the colors right without carrying the profile along
        image.convertToColorSpace(QColorSpace(QColorSpace.SRgb))

    # Paint only the pixels onto a blank image, so nothing else can come with them
    clean = QImage(image.size(), QImage.Format_RGB32 if kind == "jpg" else QImage.Format_ARGB32)
    clean.fill(0)
    painter = QPainter(clean)
    painter.drawImage(clean.rect(), image)
    painter.end()

    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not clean.save(buffer, kind.upper(), 95):
        return None
    return bytes(buffer.data()), kind


# HTML and XML aren't here, because they have places for the author and other details
TEXT = {"txt", "md", "csv", "json", "py", "js", "css", "c", "cpp", "h", "java", "lua", "luau",
        "rs", "go", "sh", "yml", "yaml", "toml", "ini", "log"}
# Kinds of MP4 track that are kept. Any other can have things like GPS, the time it was filmed or detected faces.
# That includes subtitles, because drones write where they were in those
NORMAL_TRACKS = {b"vide", b"soun", b"auxv"}
# The boxes that are needed to play a video, and where they can be. Everything else is blanked out
NEEDED = {
    b"": {b"ftyp", b"moov", b"mdat", b"wide"},
    b"moov": {b"mvhd", b"trak"},
    b"trak": {b"tkhd", b"edts", b"mdia", b"tapt"},
    b"edts": {b"elst"},
    b"mdia": {b"mdhd", b"hdlr", b"minf"},
    b"minf": {b"vmhd", b"smhd", b"hdlr", b"dinf", b"stbl"},
    b"stbl": {b"stsd", b"stts", b"ctts", b"cslg", b"stss", b"stps", b"sdtp", b"stsz", b"stsc", b"stco", b"co64", b"sgpd", b"sbgp"},
}
# The same for what's inside a video track's description
VIDEO_DETAILS = {b"avcC", b"hvcC", b"av1C", b"vpcC", b"dvcC", b"dvvC", b"dvwC", b"pasp", b"colr", b"clap", b"fiel", b"btrt",
                 b"mdcv", b"clli", b"esds", b"st3d", b"sv3d", b"gama"}


def strip_file(data, name):
    """Returns (data, True) with the hidden details removed, or (data, False) if it can't be sure."""
    kind = Path(name).suffix[1:].lower()
    try:
        if kind in ("mp4", "mov", "m4v", "m4a"):
            return _mp4(data), True
        if kind == "mp3":
            return _mp3(data), True
        if kind == "wav":
            return _wav(data), True
        if kind == "flac":
            return _flac(data), True
        if kind in TEXT:
            data.decode()  # plain text has nowhere to hide anything
            return data, True
    except (ValueError, IndexError, StructError, RecursionError):  # damaged, or not really that kind of file
        pass
    return data, False


# ---------- MP4, MOV and M4A: a tree of boxes. Unwanted ones are blanked out in place, ----------
# ---------- because removing them would move the video and break the file's index       ----------

def _boxes(data, start, end):
    while start < end:
        size, kind = unpack_from(">I4s", data, start)
        body = start + 8
        if size == 1:
            size, body = unpack_from(">Q", data, body)[0], start + 16
        elif size == 0:  # reaches to the end
            size = end - start
        stop = start + size
        if stop < body or stop > end:
            raise ValueError("Damaged file")
        yield kind, start, body, stop
        start = stop


def _zero(data, start, stop):
    if not 0 <= start <= stop <= len(data):
        raise ValueError("Damaged file")
    data[start:stop] = bytes(stop - start)


def _blank(data, start, body, stop):
    data[start + 4:start + 8] = b"free"  # players skip these
    _zero(data, body, stop)


def _clear_dates(data, body):
    size = 8 if data[body] == 1 else 4
    _zero(data, body + 4, body + 4 + size * 2)  # created and changed


def _find(data, body, stop, *path):
    for kind in path:
        found = next(((b, e) for k, _, b, e in _boxes(data, body, stop) if k == kind), None)
        if found is None:
            return None
        body, stop = found
    return body, stop


def _samples(data, table):
    """Where each piece of a track is, as (start, size). They're stored away from the track itself."""
    sizes, chunks = _find(data, *table, b"stsz"), _find(data, *table, b"stsc")
    offsets, wide = _find(data, *table, b"stco"), False
    if offsets is None:
        offsets, wide = _find(data, *table, b"co64"), True
    if not (sizes and chunks and offsets):
        raise ValueError("Can't find the track's contents")
    fixed, total = unpack_from(">II", data, sizes[0] + 4)
    runs = [unpack_from(">II", data, chunks[0] + 8 + i * 12)
            for i in range(unpack_from(">I", data, chunks[0] + 4)[0])]
    found, run = [], 0
    for chunk in range(unpack_from(">I", data, offsets[0] + 4)[0]):
        while run + 1 < len(runs) and chunk + 1 >= runs[run + 1][0]:
            run += 1
        position = unpack_from(">Q" if wide else ">I", data, offsets[0] + 8 + chunk * (8 if wide else 4))[0]
        for _ in range(runs[run][1]):
            if len(found) >= total:
                break
            size = fixed or unpack_from(">I", data, sizes[0] + 12 + len(found) * 4)[0]
            if position + size > len(data):
                raise ValueError("Damaged file")
            found.append((position, size))
            position += size
    if len(found) != total:
        raise ValueError("Can't find all of the track's contents")
    return found


def _mp4(original):
    data = bytearray(original)
    top = list(_boxes(data, 0, len(data)))
    kinds = [kind for kind, *_ in top]
    if kinds.count(b"moov") != 1 or b"moof" in kinds:  # a video in pieces has its details all over the place
        raise ValueError("Not an ordinary video")
    kept = []  # where the sound and pictures are
    for kind, start, body, stop in top:
        if kind not in NEEDED[b""]:
            _blank(data, start, body, stop)
        elif kind == b"moov":
            _clean(data, kind, body, stop)
            for inner, s, b, e in list(_boxes(data, body, stop)):
                if inner == b"trak":
                    kept += _track(data, s, b, e)
    # Whatever is left in between belonged to something that's gone, or was never part of the video
    kept = sorted(piece for piece in kept if piece[1])
    for kind, start, body, stop in top:
        if kind == b"mdat":
            position = body
            for first, size in kept:
                if first + size <= body or first >= stop:
                    continue
                if first > position:
                    _zero(data, position, first)
                position = max(position, first + size)
            if position < stop:
                _zero(data, position, stop)
    return bytes(data)


def _clean(data, kind, body, stop):
    """Blanks out every box that isn't needed, and the dates and names in the ones that are."""
    for inner, s, b, e in list(_boxes(data, body, stop)):
        if inner not in NEEDED[kind]:
            _blank(data, s, b, e)
        elif inner in NEEDED:
            _clean(data, inner, b, e)
        elif inner in (b"mvhd", b"tkhd", b"mdhd"):
            _clear_dates(data, b)
        elif inner == b"hdlr":
            _zero(data, min(b + 12, e), e)  # the name of the app or camera that made it


def _track(data, start, body, stop):
    """Returns where its contents are, or blanks it out and returns nothing if it isn't sound or pictures."""
    handler, table = _find(data, body, stop, b"mdia", b"hdlr"), _find(data, body, stop, b"mdia", b"minf", b"stbl")
    if handler is None:
        raise ValueError("Damaged file")
    kind = bytes(data[handler[0] + 8:handler[0] + 12])
    if kind not in NORMAL_TRACKS:
        _blank(data, start, body, stop)
        return []
    description = table and _find(data, *table, b"stsd")
    if not description:
        raise ValueError("Damaged file")
    pieces = _samples(data, table)
    if kind != b"soun":
        for codec, s, b, e in list(_boxes(data, description[0] + 8, description[1])):
            if e - s < 86:
                raise ValueError("Damaged file")
            _zero(data, s + 16, s + 32)  # who made the encoder, in older files
            _zero(data, s + 50, s + 82)  # and its name
            inside = s + 86
            while e - inside >= 8:
                size, inner = unpack_from(">I4s", data, inside)
                if not 8 <= size <= e - inside:
                    break
                if inner not in VIDEO_DETAILS:
                    _blank(data, inside, inside + 8, inside + size)
                elif inner in (b"avcC", b"hvcC"):
                    hevc = inner == b"hvcC"
                    _clear_notes(data, pieces, (data[inside + 8 + (21 if hevc else 4)] & 3) + 1, hevc)
                    if hevc:
                        _clear_setup(data, inside + 8 + 22, inside + size)
                inside += size
    return pieces


def _clear_notes(data, pieces, length, hevc):
    """Cameras and encoders can leave notes between the pictures, with their settings or even where they were. The
    notes stay, because their size matters, but not what they say. length is how many bytes each unit's size takes."""
    for position, size in pieces:
        end = position + size
        while position + length < end:
            start = position + length
            position = start + int.from_bytes(data[position:start], "big")
            if position > end:
                raise ValueError("Damaged video")
            _clear_note(data, start, position, hevc)


def _clear_setup(data, position, end):
    """H.265 can have notes in front of the whole video too."""
    kinds, position = data[position], position + 1
    for _ in range(kinds):
        count, position = unpack_from(">H", data, position + 1)[0], position + 3
        for _ in range(count):
            start = position + 2
            position = start + unpack_from(">H", data, position)[0]
            if position > end:
                raise ValueError("Damaged video")
            _clear_note(data, start, position, True)


def _clear_note(data, start, end, hevc):
    """Does nothing if it's part of a picture."""
    head = 2 if hevc else 1
    if end - start <= head or (data[start] >> 1 & 63 not in (39, 40) if hevc else data[start] & 31 != 6):
        return
    at = start + head
    while at + 2 < end:  # each one has its kind and its size, where 255 means there's more to add
        found = []
        for _ in range(2):
            value = 0
            while at < end and data[at] == 255:
                value, at = value + 255, at + 1
            if at >= end:
                return
            found.append(value + data[at])
            at += 1
        kind, size = found
        if kind == 5:  # free text. It can be a little longer than it says, so this goes on to the end
            data[at:end - 1] = b"\xff" * max(end - 1 - at, 0)
            return
        at += size


# ---------- audio ----------

def _mp3(data):
    while data[:3] == b"ID3" or data[:8] == b"APETAGEX":
        if data[:3] == b"ID3":
            a, b, c, d = data[6:10]
            size = (a << 21 | b << 14 | c << 7 | d) + 10 + (10 if data[5] & 0x10 else 0)
        else:
            size = unpack_from("<I", data, 12)[0] + 32
        data = data[size:].lstrip(b"\0")
    changed = True
    while changed:
        changed = False
        if data[-128:-125] == b"TAG":
            data, changed = data[:-128], True
        if data[-32:-24] == b"APETAGEX":
            size, _, flags = unpack_from("<III", data, len(data) - 20)
            size += 32 if flags >> 31 else 0
            if not 32 <= size <= len(data):
                raise ValueError("Damaged file")
            data, changed = data[:-size], True
        if data[-9:] == b"LYRICS200" and data[-15:-9].isdigit():
            size = int(data[-15:-9]) + 15
            if size > len(data):
                raise ValueError("Damaged file")
            data, changed = data[:-size], True
        if data[-10:-7] == b"3DI":  # ID3, but at the end
            a, b, c, d = data[-4:]
            size = (a << 21 | b << 14 | c << 7 | d) + 20
            if size > len(data):
                raise ValueError("Damaged file")
            data, changed = data[:-size], True
    if len(data) < 4 or data[0] != 0xFF or data[1] & 0xE0 != 0xE0:
        raise ValueError("Not an MP3")
    return data


def _wav(data):
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("Not a WAV")
    kept, position = [], 12
    while position + 8 <= len(data):
        kind, size = unpack_from("<4sI", data, position)
        chunk = data[position:position + 8 + size]
        if len(chunk) != 8 + size:
            raise ValueError("Damaged file")
        if kind in (b"fmt ", b"data", b"fact"):
            kept.append(chunk + b"\0" * (size % 2))
        position += 8 + size + size % 2
    if not {b"fmt ", b"data"} <= {chunk[:4] for chunk in kept}:
        raise ValueError("Damaged file")
    body = b"WAVE" + b"".join(kept)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def _flac(data):
    if data[:4] != b"fLaC":
        raise ValueError("Not a FLAC")
    kept, position, last = [], 4, False
    while not last:
        last, kind = data[position] >> 7, data[position] & 0x7F
        size = int.from_bytes(data[position + 1:position + 4], "big")
        if kind in (0, 3):  # how to decode it, and where to skip to
            kept.append((kind, data[position + 4:position + 4 + size]))
        position += 4 + size
    if not kept or kept[0][0] != 0 or data[position] != 0xFF:
        raise ValueError("Damaged file")
    blocks = b"".join(bytes([kind | (0x80 if i == len(kept) - 1 else 0)]) + len(block).to_bytes(3, "big") + block
                      for i, (kind, block) in enumerate(kept))
    return b"fLaC" + blocks + data[position:]