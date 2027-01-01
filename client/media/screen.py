"""Sharing a screen or camera in calls. It's sent as video if everyone's app can do that. Otherwise the
picture is cut into tiles, and the ones that changed are sent as separate pictures. Everything is encrypted,
and each share has a connection of its own, so it can't hold up anyone's voice."""
import base64
import json
import os
import struct
import subprocess
import sys
import threading
from pathlib import Path
from queue import Empty, SimpleQueue
from time import monotonic

from PySide6.QtCore import QBuffer, QIODevice, QObject, QPointF, QRect, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QImageReader, QPainter, QPen, QPolygonF

from media import capture, opus, sound, video, voice

try:
    from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QScreenCapture, QVideoSink
    from PySide6.QtWebSockets import QWebSocket
    AVAILABLE = voice.AVAILABLE
except ImportError:  # needs Qt 6.5
    AVAILABLE = False
try:
    from PySide6.QtMultimedia import QWindowCapture
except ImportError:  # needs Qt 6.6
    QWindowCapture = None

MAX_WIDTH, MAX_HEIGHT = 1920, 1200  # bigger screens are shrunk to fit
TILES_WIDTH, TILES_HEIGHT = 1600, 1000  # the same without video, which needs more data
CAMERA_WIDTH, CAMERA_HEIGHT = 1280, 720
TILE = 128  # pixels on each side
FPS, MEGABITS = 30, 8  # the most a stream uses, if the server doesn't say
TILE_MS = 120  # without video, at least this long between pictures
STILL = 10  # how many more times a picture is sent once nothing changes. Video gets sharper each time
MAX_BACKLOG = 500_000  # bytes still being sent, before it waits instead of adding more
SHARP, ROUGH = 88, 60  # picture quality when little changes, and when a lot does
MAX_STARTS = 6  # how many times a stream can start over at once. After that, once every two seconds
LABEL = ":screen"  # so its keys are never the same as the ones for sound


def places(width, height):
    """Where each tile goes, as (x, y, width, height)."""
    return [(x, y, min(TILE, width - x), min(TILE, height - y))
            for y in range(0, height, TILE) for x in range(0, width, TILE)]


# Every message starts with what it is, before it's encrypted: a picture made of tiles, video or sound.
# For pictures that's followed by whether a viewer can start there, whether it's a camera, and the size
TILES, VIDEO, SOUND = b"P", b"V", b"S"


def pack(kind, whole, camera, width, height, data):
    return kind + struct.pack(">BHH", whole | camera << 1, width, height) + data


def unpack(data):
    """Returns (whole, camera, width, height, data), or None if it's damaged."""
    if len(data) < 6:
        return None
    flags, width, height = struct.unpack_from(">BHH", data, 1)
    if not (0 < width <= MAX_WIDTH and 0 < height <= MAX_HEIGHT):
        return None
    return bool(flags & 1), bool(flags & 2), width, height, data[6:]


def pack_tiles(tiles):
    """tiles is [(number, picture bytes)]."""
    return b"".join(struct.pack(">HI", number, len(data)) + data for number, data in tiles)


def unpack_tiles(data, count):
    """count is how many there can be. Returns None if it's damaged."""
    at, tiles, seen = 0, [], set()
    while at < len(data):
        if at + 6 > len(data):
            return None
        number, length = struct.unpack_from(">HI", data, at)
        at += 6
        if number >= count or number in seen or at + length > len(data):
            return None
        seen.add(number)
        tiles.append((number, data[at:at + length]))
        at += length
    return tiles


def tile_picture(data, size):
    """One tile, or None if it isn't a JPEG of the right size. That's checked before it's unpacked, because a small
    file can claim to be enormous."""
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer, b"jpg")
    found = reader.size()
    if (found.width(), found.height()) != tuple(size):
        return None
    image = reader.read()
    return None if image.isNull() else image


class _Connection(QObject):
    """The part that both sides have. Lives in a thread of its own, like the sound does."""
    ended = Signal()

    def __init__(self, url, hello):
        super().__init__()
        self.url, self.hello = url, hello
        self.fps = FPS
        self.over = False

    @Slot()
    def begin(self):
        self.socket = QWebSocket(parent=self)
        self.socket.connected.connect(self.introduce)
        self.socket.textMessageReceived.connect(self.told)
        self.socket.binaryMessageReceived.connect(self.hear)
        self.socket.disconnected.connect(self.finish)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000 // self.fps)
        self.socket.open(QUrl(self.url))

    @Slot()
    def introduce(self):
        self.socket.sendTextMessage(json.dumps(self.hello))

    @Slot(str)
    def told(self, text):
        pass

    @Slot("QByteArray")
    def hear(self, data):
        pass

    @Slot()
    def tick(self):
        pass

    def clean_up(self):
        pass

    @Slot()
    def finish(self):
        if not self.over:
            self.over = True
            self.timer.stop()
            self.clean_up()
            self.socket.close()
            self.ended.emit()
            QTimer.singleShot(200, QThread.currentThread().quit)


class _Sender(_Connection):
    wanted = Signal()  # it's ready for the next picture

    def __init__(self, url, token, secret, call_id, my_id, session, camera, with_sound, fps, megabits):
        # The server only gets the first part of the session. The rest is sent to the others with your voice
        super().__init__(url, {"token": token, "session": base64.b64encode(session[:16]).decode()})
        self.sealer = voice.Sealer(secret, call_id, my_id, session, LABEL)
        self.camera, self.with_sound, self.fps, self.megabits = camera, with_sound, fps, megabits
        self.sound = None
        self.viewers = 0
        self.level = 0  # the best kind of video that everyone can show, as in video.py. 0 means tiles
        self.whole = True  # whether the next picture has to make sense on its own, for a new viewer
        self.asked, self.ticks = 0, 0  # how many pictures are on their way here
        self.size = self.last = None
        self.still = 0  # how many times the last picture was repeated
        self.encoder, self.round, self.using = None, 0, 0  # the round goes up with every new encoder
        self.encoded = SimpleQueue()  # (round, whether it's the first, data) from the video's own thread, or (round, None, None)
        self.tiles, self.rough = {}, set()  # what the viewers have now, and which of those are in low quality

    @Slot()
    def begin(self):
        super().begin()
        # Looks for finished video here, because telling Qt about it from a thread that isn't Qt's can crash the app
        self.emptier = QTimer(self)
        self.emptier.timeout.connect(self.take_encoded)
        self.emptier.start(5)
        if self.with_sound:
            self.sound_encoder = opus.Encoder(channels=sound.CHANNELS, bitrate=sound.BITRATE)
            self.sound = sound.ComputerSound(self, self.send_sound)

    @Slot(str)
    def told(self, text):
        try:
            message = json.loads(text)
            if not isinstance(message, dict):
                return
        except (ValueError, RecursionError):
            return
        if message.get("type") == "whole":
            self.whole = True
        elif message.get("type") == "viewers":
            count, level = message.get("count", 0), message.get("video", 0)
            if type(count) is not int or level not in (0, 1, 2):
                return
            self.viewers = count
            self.level = min(level, video.support()[1]) if self.level != -1 else -1
            if not self.viewers:
                self.stop_encoder()
        elif message.get("type") == "ended":
            self.finish()

    @Slot()
    def tick(self):
        self.ticks += 1
        if self.level <= 0 and self.ticks % max(1, round(TILE_MS * self.fps / 1000)):
            return
        # Two at once, so the next one is ready as soon as this one is done
        if self.viewers and self.asked < 2 and self.socket.bytesToWrite() < MAX_BACKLOG:
            self.asked += 1
            self.wanted.emit()

    def send(self, flag, message):
        """The flag isn't encrypted, so the server knows which messages it can skip."""
        self.socket.sendBinaryMessage(flag + self.sealer.seal(message))

    def send_sound(self, samples):
        if self.viewers and self.socket.bytesToWrite() < MAX_BACKLOG:
            self.send(b"\2", SOUND + self.sound_encoder.encode(samples))

    @Slot(object)
    def take(self, image):
        """image is None if nothing changed."""
        self.asked = max(0, self.asked - 1)
        if self.over or not self.viewers:
            return
        if self.whole:
            self.still = 0
        if image is None or image.isNull():
            if self.last is None or self.still >= STILL:
                return
            self.still += 1
            image = self.last
        else:
            self.still = 0
        largest = (CAMERA_WIDTH, CAMERA_HEIGHT) if self.camera else (MAX_WIDTH, MAX_HEIGHT) if self.level > 0 else (
            TILES_WIDTH, TILES_HEIGHT)
        if image.width() > largest[0] or image.height() > largest[1]:
            image = image.scaled(*largest, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if self.level > 0 and (image.width() | image.height()) & 1:  # video needs even sizes
            image = image.copy(0, 0, image.width() & ~1, image.height() & ~1)
        self.last = image = image.convertToFormat(QImage.Format_RGB32)
        size = image.width(), image.height()
        if size != self.size:
            self.size, self.whole = size, True
            self.tiles, self.rough = {}, set()
        if self.level > 0:
            self.take_video(image)
        else:
            self.take_tiles(image)

    # Video

    def take_video(self, image):
        if self.whole or not self.encoder or self.using != self.level:
            # Viewers can only start at the beginning, so a new one starts over
            self.stop_encoder()
            self.whole, self.using = False, self.level
            number, color = self.round, video.HALF_COLOR if self.camera else self.level
            self.encoder = video.Encoder(*self.size, color, self.fps, self.megabits,
                                         lambda first, data: self.encoded.put((number, first, data)),
                                         lambda: self.encoded.put((number, None, None)))
        self.encoder.write(image.constBits())

    def stop_encoder(self):
        self.round += 1
        if self.encoder:
            self.encoder.stop()
            self.encoder = None

    @Slot()
    def take_encoded(self):
        while not self.over:
            try:
                number, first, data = self.encoded.get_nowait()
            except Empty:
                return
            self.give_up_on_video(number) if data is None else self.send_video(number, first, data)

    def send_video(self, number, first, data):
        if number == self.round and not self.over:
            self.send(b"\1" if first else b"\0", pack(VIDEO, first, self.camera, *self.size, bytes(data)))

    def give_up_on_video(self, number):
        if number == self.round and not self.over:
            print("The video encoder stopped, so separate pictures are sent instead")
            self.stop_encoder()
            self.level, self.whole, self.size = -1, True, None

    # Tiles

    def take_tiles(self, image):
        whole, self.whole = self.whole, False
        spots, changed = places(*self.size), []
        for number, spot in enumerate(spots):
            tile = image.copy(*spot)
            if whole or self.tiles.get(number) != tile:
                changed.append(number)
                self.tiles[number] = tile
        busy = len(changed) > len(spots) // 3 and not whole
        quality = ROUGH if busy else SHARP
        if busy:
            self.rough.update(changed)
        else:
            self.rough.difference_update(changed)
            again = sorted(self.rough)[:12]  # now that it's calmer, these can be sharpened
            self.rough.difference_update(again)
            changed += again
        if changed:
            self.send(b"\1" if whole else b"\0", pack(TILES, whole, self.camera, *self.size, pack_tiles([
                (number, self.picture(self.tiles[number], quality)) for number in changed])))

    def picture(self, tile, quality):
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        tile.save(buffer, "JPG", quality)
        return bytes(buffer.data())

    def clean_up(self):
        self.emptier.stop()
        self.stop_encoder()
        if self.sound:
            self.sound.stop()


class _Watcher(_Connection):
    shown = Signal()  # there's a new picture in latest
    started = Signal(bool)  # whether it's a camera, once that's known
    has_sound = Signal()

    def __init__(self, url, token, secret, call_id, user_id, session, speaker, volume):
        super().__init__(url, {"token": token, "watch": user_id})
        self.opener = voice.Opener(secret, call_id, user_id, session, LABEL)
        self.speaker, self.volume = speaker, volume
        self.canvas = self.decoder = self.player = self.camera = None
        self.lock, self.latest, self.told_window = threading.Lock(), None, False
        self.fps = 60  # how often it looks for a new picture to show
        self.starts, self.started_at = MAX_STARTS, monotonic()

    @Slot()
    def introduce(self):
        self.hello["video"] = video.support()[1]
        super().introduce()

    @Slot(str)
    def told(self, text):
        if '"ended"' in text:
            self.finish()

    def show(self, image):
        """From any thread. Only the newest picture is kept, so a slow computer skips some instead of
        falling further and further behind."""
        with self.lock:
            self.latest = image

    @Slot()
    def tick(self):
        """Tells the window about a new picture. Not from show(), because that isn't in one of Qt's threads, and
        that can crash the app."""
        with self.lock:
            new = self.latest is not None and not self.told_window
            self.told_window = self.told_window or new
        if new:
            self.shown.emit()

    def take(self):
        with self.lock:
            image, self.latest, self.told_window = self.latest, None, False
        return image

    @Slot("QByteArray")
    def hear(self, data):
        opened = self.opener.open(bytes(data)[1:])
        if self.over or not opened:
            return
        if opened[:1] == SOUND:
            self.hear_sound(opened[1:])
            return
        found = unpack(opened)
        if not found:
            return
        whole, camera, width, height, data = found
        if camera != self.camera:
            self.camera = camera
            self.started.emit(camera)
        if opened[:1] == VIDEO:
            if whole:
                self.stop_decoder()
                now = monotonic()
                self.starts, self.started_at = min(MAX_STARTS, self.starts + (now - self.started_at) / 2) - 1, now
                if self.starts < 0:  # each one is a new program, so too many would slow down the whole computer
                    self.finish()
                    return
                self.decoder = video.Decoder(width, height, lambda picture: self.show(
                    QImage(bytes(picture), width, height, width * 4, QImage.Format_RGB32).copy()))
            if self.decoder:
                self.decoder.write(data)
        elif opened[:1] == TILES:
            self.stop_decoder()
            self.draw(whole, width, height, data)

    def draw(self, whole, width, height, data):
        spots = places(width, height)
        tiles = unpack_tiles(data, len(spots))
        if tiles is None:
            return
        if self.canvas is None or (self.canvas.width(), self.canvas.height()) != (width, height):
            if not whole:
                return
            self.canvas = QImage(width, height, QImage.Format_RGB32)
            self.canvas.fill(Qt.black)
        painter = QPainter(self.canvas)
        for number, picture in tiles:
            tile = tile_picture(picture, spots[number][2:])
            if tile is not None:
                painter.drawImage(QRect(*spots[number]), tile)
        painter.end()
        self.show(self.canvas.copy())

    def hear_sound(self, data):
        if self.player is None:
            if not opus.load():
                return
            self.player = sound.Player(self, self.speaker, self.volume)
            self.has_sound.emit()
        self.player.hear(data)

    @Slot(int)
    def set_volume(self, volume):
        self.volume = volume
        if self.player:
            self.player.volume = volume

    def stop_decoder(self):
        if self.decoder:
            self.decoder.stop()
            self.decoder = None

    def clean_up(self):
        self.stop_decoder()
        if self.player:
            self.player.stop()


class _Runner(QObject):
    """Runs a connection in its thread, and keeps both alive until they're done."""
    _running = set()

    def __init__(self, connection):
        super().__init__()
        self.connection, self.worker = connection, QThread()
        connection.moveToThread(self.worker)
        self.worker.started.connect(connection.begin)
        self.worker.finished.connect(connection.deleteLater)
        self.worker.finished.connect(self.done)
        _Runner._running.add(self)
        self.worker.start()

    @Slot()
    def done(self):
        self.worker.wait()
        _Runner._running.discard(self)


def _address(server, call_id):
    return server.replace("http", "ws", 1) + f"/calls/{call_id}/screen"


def on_wayland():
    """The app itself can still be using X11 there, but then it can't see the rest of the screen."""
    return sys.platform.startswith("linux") and (
        QGuiApplication.platformName().startswith("wayland") or bool(os.environ.get("WAYLAND_DISPLAY"))
        or os.environ.get("XDG_SESSION_TYPE") == "wayland")


def choices():
    """What can be shared, as {name: the screen or window}. None if the system asks, as it does on Wayland."""
    if on_wayland():
        return None
    found, screens = {}, QGuiApplication.screens()
    for number, screen in enumerate(screens, 1):
        size = screen.size() * screen.devicePixelRatio()
        found[f"Screen {number} ({size.width()} × {size.height()})" if len(screens) > 1 else "Entire screen"] = screen
    for window in QWindowCapture.capturableWindows() if QWindowCapture else []:
        title = window.description().strip()
        if title and len(found) < 14:
            title = title if len(title) <= 40 else title[:39] + "…"
            found.setdefault(title, window)
    return found


def cameras():
    """A list of (ID, name)."""
    if not AVAILABLE:
        return []
    return [(bytes(camera.id()).decode(errors="replace"), camera.description()) for camera in QMediaDevices.videoInputs()]


def find_camera(wanted):
    """The one with this ID, or the system's default if it isn't plugged in, or None if there aren't any."""
    for camera in QMediaDevices.videoInputs():
        if bytes(camera.id()).decode(errors="replace") == wanted:
            return camera
    default = QMediaDevices.defaultVideoInput()
    return None if default.isNull() else default


class WaylandScreen(QObject):
    """Runs capture.py, and keeps its newest picture."""
    ready = Signal()  # there's a first picture, so they chose something
    ended = Signal(int, str)  # its exit code, and what it said

    def __init__(self, parent, fps):
        super().__init__(parent)
        self.frame = None  # (width, height, pixels)
        self.news = SimpleQueue()  # what the threads below noticed. Only Qt's own threads can safely tell Qt about it
        self.looking = QTimer(self)
        self.looking.timeout.connect(self.look)
        self.looking.start(30)
        # The system's own Python, because that's the one that has what it needs. -I leaves out the app's packages
        python = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
        self.process = subprocess.Popen(
            [python, "-I", str(Path(__file__).with_name("capture.py")), str(MAX_WIDTH), str(MAX_HEIGHT), str(fps)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.said = bytearray()
        self.listener = threading.Thread(target=self.listen, daemon=True)
        self.listener.start()
        threading.Thread(target=self.read, daemon=True).start()

    def listen(self):
        for line in self.process.stderr:
            self.said += line
            del self.said[:-2000]

    def read(self):
        """In a thread of its own."""
        pipe, first = self.process.stdout, True
        while head := pipe.read(4):
            if len(head) < 4:
                break
            width, height = struct.unpack(">HH", head)
            data = pipe.read(width * height * 4)
            if len(data) < width * height * 4:
                break
            self.frame = width, height, data
            if first:
                first = False
                self.news.put(None)
        code = self.process.wait()
        self.listener.join(2)
        self.news.put((code, bytes(self.said).decode(errors="replace").strip()))

    @Slot()
    def look(self):
        while True:
            try:
                news = self.news.get_nowait()
            except Empty:
                return
            self.ready.emit() if news is None else self.ended.emit(*news)

    def stop(self):
        self.frame = None
        self.looking.stop()
        try:
            self.process.stdin.close()  # which tells it to stop
        except OSError:
            pass


def draw_mouse(image, screen):
    """Most systems leave the mouse out of what they capture."""
    area, mouse = screen.geometry(), QCursor.pos()
    if not area.contains(mouse) or not area.width():
        return
    scale = image.width() / area.width()
    x, y = (mouse.x() - area.x()) * scale, (mouse.y() - area.y()) * scale
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor("#000000"), 1.2 * scale))
    painter.setBrush(QColor("#ffffff"))
    painter.drawPolygon(QPolygonF([QPointF(x + across * scale, y + down * scale) for across, down in (
        (0, 0), (0, 17), (4, 13.2), (6.8, 19.4), (9.4, 18.2), (6.7, 12.2), (12, 12.2))]))
    painter.end()


class ScreenShare(QObject):
    """Shares a screen, window or camera, used from the window."""
    ended = Signal(str)  # with what went wrong, or ""
    _take = Signal(object)
    _stop = Signal()

    def __init__(self, parent, camera, target, with_sound, limits, server, token, secret, call_id, my_id):
        """camera says if the target is one, instead of a screen or window. Without a target, the system asks.
        limits has what the server allows, like {"stream_fps": 60}."""
        super().__init__(parent)
        self.camera = camera
        fps = max(5, min(120, int(limits.get("stream_fps", FPS))))
        megabits = max(1, min(100, limits.get("stream_megabits", MEGABITS)))
        self.session_key = os.urandom(48)  # for the others in the call, see _Engine.tell_about_screen in voice.py
        self.details = (_address(server, call_id), token, secret, call_id, my_id, self.session_key, camera,
                        with_sound and not camera and sound.can_catch(), fps, megabits)
        self.target, self.frame, self.runner, self.over = target, None, None, False
        self.given = None  # the picture that was sent last, and where the mouse was
        self.grabbing = False  # taking pictures the older way, if the newer one doesn't work
        self.is_screen = not camera and hasattr(target, "grabWindow")
        self.capture = self.wayland = None
        if target is None:
            self.wayland = WaylandScreen(self, fps)
            self.wayland.ready.connect(self.connect_now)
            self.wayland.ended.connect(self.wayland_ended)
            return
        self.session, self.sink = QMediaCaptureSession(self), QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.new_frame)
        self.session.setVideoSink(self.sink)
        if camera:
            self.capture = QCamera(target, self)
            best = max((choice for choice in target.videoFormats()
                        if choice.resolution().width() <= CAMERA_WIDTH and choice.maxFrameRate() >= 20),
                       key=lambda choice: choice.resolution().width() * choice.resolution().height(), default=None)
            if best is not None:
                self.capture.setCameraFormat(best)
            self.session.setCamera(self.capture)
        elif self.is_screen:
            self.capture = QScreenCapture(self)
            self.capture.setScreen(target)
            self.session.setScreenCapture(self.capture)
        else:
            self.capture = QWindowCapture(self)
            self.capture.setWindow(target)
            self.session.setWindowCapture(self.capture)
        self.capture.errorOccurred.connect(self.failed)
        self.capture.start()

    def new_frame(self, frame):
        if frame.isValid() and not self.over:
            self.frame = frame
            self.connect_now()

    @Slot()
    def connect_now(self):
        """Once there's something to show, which on some systems is after you've chosen a screen."""
        if self.runner is None and not self.over:
            sender = _Sender(*self.details)
            self.runner = _Runner(sender)
            sender.wanted.connect(self.supply)
            sender.ended.connect(self.lost)
            self._take.connect(sender.take)
            self._stop.connect(sender.finish)

    @Slot()
    def supply(self):
        if not self.over:
            self._take.emit(self.picture())

    def picture(self):
        """What's there now, or None if nothing changed since the last one."""
        if self.wayland:
            frame = self.wayland.frame
            if frame is None or frame is self.given:
                return None
            self.given = frame
            width, height, data = frame
            return QImage(data, width, height, width * 4, QImage.Format_RGB32).copy()  # the mouse is already in it
        if self.grabbing:
            image = self.target.grabWindow(0).toImage()
        else:
            now = self.frame, QCursor.pos() if self.is_screen else None
            if self.frame is None or now == self.given:
                return None
            self.given = now
            image = self.frame.toImage()
        if self.is_screen and not image.isNull():
            image = image.convertToFormat(QImage.Format_RGB32)
            draw_mouse(image, self.target)
        return image

    def preview(self):
        """What the camera sees now, or None."""
        frame = self.frame if self.camera and not self.over else None
        image = frame.toImage() if frame is not None else None
        return None if image is None or image.isNull() else image

    @Slot(int, str)
    def wayland_ended(self, code, said):
        if self.over:
            return
        if said:
            print(f"Screen capture: {said}")
        if code < 0:
            print(f"Screen capture crashed (signal {-code})")
        self.stop("" if code in (0, capture.CANCELLED) else
                  "Install python3-gobject and pipewire-gstreamer to share your screen" if code == capture.MISSING else
                  "Your screen couldn't be captured")

    def failed(self, error, text):
        if self.over or self.grabbing or getattr(error, "value", 1) == 0:
            return
        if self.is_screen:
            self.grabbing = True
            self.connect_now()
        else:
            print(f"Couldn't capture the {'camera' if self.camera else 'screen'}: {text}")
            self.stop("Your camera couldn't be used" if self.camera else "Your screen couldn't be captured")

    @Slot()
    def lost(self):
        self.stop("")

    def stop(self, problem=""):
        if self.over:
            return
        self.over = True
        if self.wayland:
            self.wayland.stop()
        else:
            self.capture.stop()
        self.frame = None
        self._stop.emit()
        self.ended.emit(problem)
        self.deleteLater()


class ScreenWatch(QObject):
    """Watches someone's screen or camera, used from the window."""
    shown = Signal(object)
    started = Signal(bool)  # whether it's a camera
    has_sound = Signal()
    ended = Signal()
    _volume = Signal(int)
    _stop = Signal()

    def __init__(self, server, token, secret, call_id, user_id, session, speaker, volume):
        super().__init__()
        self.watcher = _Watcher(_address(server, call_id), token, secret, call_id, user_id, session, speaker, volume)
        self.runner = _Runner(self.watcher)
        self.watcher.shown.connect(self.new_picture)
        self.watcher.started.connect(self.started)
        self.watcher.has_sound.connect(self.has_sound)
        self.watcher.ended.connect(self.ended)
        self._volume.connect(self.watcher.set_volume)
        self._stop.connect(self.watcher.finish)

    @Slot()
    def new_picture(self):
        image = self.watcher.take()
        if image is not None:
            self.shown.emit(image)

    def set_volume(self, volume):
        """In percent."""
        self._volume.emit(volume)

    def stop(self):
        self._stop.emit()