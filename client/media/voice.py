"""The sound part of a call: microphone, speakers, encryption and the connection to the server.
It all runs in its own thread, so the sound doesn't stutter while the window is busy."""
import base64
import hashlib
import json
import math
import struct
import uuid
from array import array
from collections import deque
from functools import lru_cache
from time import monotonic

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Signal, Slot

from media import opus

try:  # some Linux packages leave these out
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices
    from PySide6.QtWebSockets import QWebSocket
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

RATE = opus.RATE  # samples per second, as good as a CD
FRAME = opus.FRAME  # samples sent at a time, which is 40 ms
SILENCE = array("h", bytes(FRAME * 2))
START_FRAMES = 2  # how many to collect from someone before playing them, so small delays aren't heard
MAX_FRAMES = 8  # more than this waiting means we're behind, so the oldest are skipped
SILENT_SECONDS = 15  # hearing nothing at all from the server for this long means the connection is gone
SCREEN_SECONDS = 1  # how often to tell the others about a screen you're sharing, in case they just joined
MAX_LISTS = 4000  # how many times the people in a call can change before it ends
QUIET_FRAMES = 10  # how many quiet ones are still sent after you stop talking in a group


# ---------- compression ----------
# Opus if everyone in the call has it. If not, mu-law, like phone calls use, at 24000 samples per second.
# Either way every piece is the same size whatever is said, or the sizes could give away parts of a call

def _compress(sample):
    sign, level = (0x80, -sample) if sample < 0 else (0, sample)
    level = min(level, 32635) + 132
    exponent = level.bit_length() - 8
    return ~(sign | exponent << 4 | level >> exponent + 3 & 0x0F) & 0xFF


def _expand(value):
    value = ~value & 0xFF
    level = ((value & 0x0F) << 3) + 132 << (value >> 4 & 7)
    return 132 - level if value & 0x80 else level - 132


@lru_cache(maxsize=None)
def _tables():
    return bytes(_compress(i if i < 32768 else i - 65536) for i in range(65536)), [_expand(i) for i in range(256)]


def compress(samples):
    """An array of 16-bit samples -> bytes, one for every two samples."""
    table = _tables()[0]
    before = array("h", [samples[0]]) + samples  # each pair is blended with its neighbor, so nothing whistles
    return bytes([table[(a + 2 * b + c) // 4 & 0xFFFF]
                  for a, b, c in zip(before[0::2], samples[0::2], samples[1::2])])


def expand(data):
    table = _tables()[1]
    found = [table[value] for value in data]
    out = array("h", bytes(len(found) * 4))
    out[0::2] = array("h", found)
    out[1::2] = array("h", [(a + b) // 2 for a, b in zip(found, found[1:] + found[-1:])])
    return out


def to_device(samples, channels):
    if channels == 1:
        return samples.tobytes()
    out = array("h", bytes(len(samples) * 4))
    out[0::2] = out[1::2] = samples  # the same in both ears
    return out.tobytes()


def from_device(data, channels):
    samples = array("h", data)
    if channels == 1:
        return samples
    return array("h", [(left + right) // 2 for left, right in zip(samples[0::2], samples[1::2])])


def amplify(samples, percent):
    if percent == 100:
        return samples
    return array("h", [max(-32768, min(32767, sample * percent // 100)) for sample in samples])


class Limiter:
    """Turns someone up or down, but never past a safe loudness. Otherwise someone could send the loudest
    sound there is and hurt people's ears, especially if they'd been turned up."""
    LOUDEST = 6000  # on average, about as loud as someone talking right into a good microphone
    PEAK = 20000  # for any single moment. The most there could be is 32767

    def __init__(self):
        self.gain = 1.0  # 1 changes nothing

    def apply(self, samples, percent):
        if not percent:
            return array("h", bytes(len(samples) * 2))
        average = math.sqrt(sum(sample * sample for sample in samples) / len(samples))
        peak = max(max(samples), -min(samples))
        # What this piece needs. Quieting starts right away, and getting louder again takes about a second
        need = min(1.0, self.LOUDEST / max(average * percent / 100, 1), self.PEAK / max(peak * percent / 100, 1))
        self.gain = min(need, self.gain + 0.04)
        scale = percent / 100 * self.gain
        return samples if scale == 1 else array("h", [int(sample * scale) for sample in samples])


def mix(parts):
    """Plays several people at once. parts has the samples from each."""
    if len(parts) == 1:
        return parts[0]
    return array("h", [max(-32768, min(32767, sum(moment))) for moment in zip(*parts)])


# ---------- microphones and speakers ----------

def _device_id(device):
    return bytes(device.id()).decode(errors="replace")


def devices(inputs):
    """A list of (ID, name) for the microphones, or the speakers."""
    found = QMediaDevices.audioInputs() if inputs else QMediaDevices.audioOutputs()
    return [(_device_id(device), device.description()) for device in found]


def find_device(inputs, wanted):
    """The one with this ID, or the system's default if it isn't plugged in."""
    for device in QMediaDevices.audioInputs() if inputs else QMediaDevices.audioOutputs():
        if _device_id(device) == wanted:
            return device
    return QMediaDevices.defaultAudioInput() if inputs else QMediaDevices.defaultAudioOutput()


def pick_format(device, channels):
    """(format, channels) that a device can do, or None. channels are the numbers of them to try."""
    if device.isNull():
        return None
    for count in channels:
        choice = QAudioFormat()
        choice.setSampleRate(RATE)
        choice.setChannelCount(count)
        choice.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if device.isFormatSupported(choice):
            return choice, count
    return None


# ---------- encryption ----------
# Everyone in a call has their own key for sending, made from the chat's key. It also depends on the call and on
# the random session of everyone who's in it right now. Yours is new each time, so old sound can't be played to you.
# In a chat between two people, sessions are also used to agree on a secret that's forgotten afterwards. Someone who
# gets the chat's key later still can't open a call that they recorded.

def _person_key(secret, call_id, user_id, session, label=""):
    """label is for things besides sound, so they get keys of their own."""
    info = f"Derek Chat call:{call_id}:{user_id}{label}".encode()
    return AESGCM(HKDF(SHA256(), 32, salt=session, info=info).derive(secret))


class Sealer:
    """Encrypts what you say. Each piece is numbered, so the server can't change, repeat or reorder them."""

    def __init__(self, secret, call_id, user_id, session, label=""):
        self.key, self.count = _person_key(secret, call_id, user_id, session, label), 0

    def seal(self, frame):
        self.count += 1
        number = self.count.to_bytes(8, "big")
        return number + self.key.encrypt(bytes(4) + number, frame, None)


class Opener:
    """Decrypts what one person says."""

    def __init__(self, secret, call_id, user_id, session, label=""):
        self.key, self.count = _person_key(secret, call_id, user_id, session, label), 0

    def open(self, data):
        """Returns None if it wasn't really from them, or was already played."""
        number = int.from_bytes(data[:8], "big")
        if number <= self.count:
            return None
        try:
            frame = self.key.decrypt(bytes(4) + data[:8], data[8:], None)
        except (InvalidTag, ValueError):
            return None
        self.count = number
        return frame


class Gathering:
    """One list of the people in a call. Each piece of sound starts with its tag, so it's opened with the right keys."""

    def __init__(self, secret, call_id, my_id, private, sessions, group):
        """sessions is {user ID: session} with everyone in it. Raises ValueError if they aren't right."""
        if not group and len(sessions) == 2:
            other, = (session for user_id, session in sessions.items() if user_id != my_id)
            secret += private.exchange(X25519PublicKey.from_public_bytes(other))
        people = b"".join(user_id.encode() + session for user_id, session in sorted(sessions.items()))
        self.salt = hashlib.sha256(b"Derek Chat people:" + call_id.encode() + b":" + people).digest()
        self.tag, self.secret, self.call_id, self.sessions = self.salt[:8], secret, call_id, sessions
        self.sealer, self.openers = Sealer(secret, call_id, my_id, self.salt), {}

    def open(self, user_id, data):
        if user_id not in self.sessions:
            return None
        if user_id not in self.openers:
            self.openers[user_id] = Opener(self.secret, self.call_id, user_id, self.salt)
        return self.openers[user_id].open(data)


def split(bundle):
    """The (user ID, data) pairs in what the server sent."""
    at, found = 0, []
    while at + 18 <= len(bundle):
        user_id, length = struct.unpack_from(">16sH", bundle, at)
        found.append((str(uuid.UUID(bytes=user_id)), bundle[at + 18:at + 18 + length]))
        at += 18 + length
    return found


# ---------- the call ----------

class _Person:
    """Someone else in the call."""

    def __init__(self, session):
        self.session = session
        self.screen = None  # what they said about the screen they're sharing
        self.decoder = opus.Decoder() if opus.load() else None
        self.waiting = deque()  # what they said that hasn't been played yet
        self.playing = False
        self.loud_at = 0
        self.limiter = Limiter()

    def hear(self, frame):
        """Takes a decrypted piece. Its first byte says which kind of compression it has."""
        kind, data, samples = frame[:1], frame[1:], None
        if kind == b"\1" and self.decoder:
            samples = self.decoder.decode(data)
        elif kind == b"\0" and len(data) == FRAME // 2:
            samples = expand(data)
        if samples is not None:
            self.waiting.append(samples)
            while len(self.waiting) > MAX_FRAMES:
                self.waiting.popleft()


class SpeechDetector:
    """Tells talking from background noise. In groups only talking is sent, or a big call would need far
    too much bandwidth."""

    def __init__(self):
        self.noise = 200.0  # how loud the room usually is
        self.left = 0  # quiet frames still to send
        self.before = None  # the last quiet one, so the start of a word isn't cut off

    def pick(self, samples):
        """Returns the frames to send now, which can be none."""
        level = math.sqrt(sum(sample * sample for sample in samples[::12]) / (len(samples) / 12))
        talking = level > max(150, self.noise * 2.5)
        # Follows a quieter room right away, and a louder one slowly
        self.noise = level if level < self.noise else self.noise + min((level - self.noise) * 0.01, 2)
        if talking:
            started, self.left, self.before = self.before if not self.left else None, QUIET_FRAMES, None
            return [samples] if started is None else [started, samples]
        if self.left:
            self.left -= 1
            return [samples]
        self.before = samples
        return []


class _Engine(QObject):
    """Lives in the call's thread. Everything here has to be made and used in that thread."""
    people = Signal(object)
    screens = Signal(object)
    speaking = Signal(object)
    ended = Signal(str)
    problem = Signal(str)  # what's missing, or "" if nothing is

    def __init__(self, url, token, call_id, my_id, secret, group, settings):
        super().__init__()
        self.url, self.token, self.call_id, self.my_id, self.secret, self.group = url, token, call_id, my_id, secret, group
        # "mic" and "speaker" are device IDs. "mic_volume", and "volumes" for each user ID, are percentages
        self.settings = settings
        self.private = X25519PrivateKey.generate()
        self.session = self.private.public_key().public_bytes_raw()
        self.gatherings = {}  # tag -> Gathering. All are kept, because one that comes back has to keep counting
        self.now = None  # the newest one
        self.sharing = None  # your own screen's session, see ScreenShare
        self.told_at = 0  # when the others last heard about it
        self.listed = {}  # user ID -> the screen sessions that the server says there are
        self.others = {}  # user ID -> _Person
        self.detector = SpeechDetector()
        self.limiter = Limiter()
        self.encoder = opus.Encoder() if opus.load() else None
        self.use_opus = False  # until we know that everyone has it
        self.mic = self.speaker = self.mic_data = self.speaker_data = None
        self.mic_id = self.speaker_id = None
        self.open_now = False  # whether the microphone and speakers are in use
        self.recorded = b""
        self.heard = set()  # who's talking, as last reported
        self.muted = self.over = self.connected = False

    @Slot()
    def begin(self):
        self.last_heard = monotonic()
        self.socket = QWebSocket(parent=self)
        self.socket.connected.connect(self.introduce)
        self.socket.textMessageReceived.connect(self.told)
        self.socket.binaryMessageReceived.connect(self.hear)
        self.socket.disconnected.connect(self.lost)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(250)
        self.player = QTimer(self)  # keeps the speakers supplied
        self.player.setTimerType(Qt.PreciseTimer)
        self.player.timeout.connect(self.play)
        self.socket.open(QUrl(self.url))

    @Slot()
    def introduce(self):
        self.connected = True
        self.last_heard = monotonic()
        # The token isn't in the address, because those get logged
        self.socket.sendTextMessage(json.dumps({"token": self.token, "session": base64.b64encode(self.session).decode(),
                                                "opus": self.encoder is not None}))

    @Slot(object)
    def adjust(self, changes):
        """Takes new settings. Also notices when something was plugged in or out."""
        if "screen" in changes:
            self.sharing = changes.pop("screen")
            self.tell_about_screen()
            self.show_screens()
            return
        self.settings["volumes"].update(changes.pop("volumes", {}))
        self.settings.update(changes)
        if self.open_now and not self.over:
            self.open_devices()

    def open_devices(self):
        mic, speaker = find_device(True, self.settings["mic"]), find_device(False, self.settings["speaker"])
        if self.mic_data is None or _device_id(mic) != self.mic_id:
            self.close_device(self.mic)
            self.mic = self.mic_data = None
            self.open_mic(mic)
        if self.speaker_data is None or _device_id(speaker) != self.speaker_id:
            self.close_device(self.speaker)
            self.speaker = self.speaker_data = None
            self.open_speaker(speaker)
        self.problem.emit("No microphone found" if self.mic_data is None else
                          "No speakers found" if self.speaker_data is None else "")

    def close_device(self, device):
        if device is not None:
            device.stop()
            device.deleteLater()

    def open_mic(self, device):
        found = pick_format(device, (1, 2))
        if not found:
            return
        choice, self.mic_channels = found
        self.mic = QAudioSource(device, choice, self)
        self.mic_id, self.recorded = _device_id(device), b""
        self.mic_data = self.mic.start()
        if self.mic_data is not None:
            self.mic_data.readyRead.connect(self.record)

    def open_speaker(self, device):
        found = pick_format(device, (2, 1))  # with one channel, some systems only use the left ear
        if not found:
            return
        choice, self.speaker_channels = found
        self.speaker = QAudioSink(device, choice, self)
        self.speaker.setBufferSize(FRAME * 2 * self.speaker_channels * 5)
        self.speaker_id = _device_id(device)
        self.speaker_data = self.speaker.start()

    @Slot()
    def record(self):
        if self.over or self.mic_data is None:
            return
        self.recorded += bytes(self.mic_data.readAll())
        size = FRAME * 2 * self.mic_channels
        while len(self.recorded) >= size:
            data, self.recorded = self.recorded[:size], self.recorded[size:]
            if self.muted:
                if not self.group:  # silence between two people, so the server can't tell
                    self.send(SILENCE)
                continue
            samples = amplify(from_device(data, self.mic_channels), self.settings["mic_volume"])
            for frame in self.detector.pick(samples) if self.group else [samples]:
                self.send(frame)

    def send(self, samples):
        if not self.connected or self.now is None or self.socket.bytesToWrite() > 6000:
            return  # the connection can't keep up, and late sound is worse than missing sound
        piece = b"\1" + self.encoder.encode(samples) if self.use_opus else b"\0" + compress(samples)
        self.socket.sendBinaryMessage(self.now.tag + self.now.sealer.seal(piece))

    def tell_about_screen(self):
        """The server passes screens on, but only the person sharing one can say that it's real. This also has the
        part of its key that the server never sees."""
        self.told_at = monotonic()
        if self.connected and self.now is not None:
            self.socket.sendBinaryMessage(self.now.tag + self.now.sealer.seal(b"\2" + (self.sharing or b"")))

    def show_screens(self):
        """Reports the ones that the server has and the person sharing it said is theirs."""
        said = {user_id: person.screen for user_id, person in self.others.items()}
        said[self.my_id] = self.sharing
        self.screens.emit({user_id: said[user_id] for user_id, public in self.listed.items()
                           if said.get(user_id) and said[user_id][:16] == public})

    @Slot("QByteArray")
    def hear(self, data):
        self.last_heard = monotonic()
        if self.over:
            return
        for user_id, piece in split(bytes(data)):
            person, gathering = self.others.get(user_id), self.gatherings.get(piece[:8])
            if not person or not gathering or gathering.sessions.get(user_id) != person.session:
                continue
            frame = gathering.open(user_id, piece[8:])
            if frame is None:
                continue
            if frame[:1] == b"\2":
                screen = frame[1:] if len(frame) == 49 else None
                if screen != person.screen:
                    person.screen = screen
                    self.show_screens()
            else:
                person.hear(frame)

    @Slot()
    def play(self):
        """Mixes the next bit of everyone's sound whenever the speakers are about to run out."""
        if self.speaker_data is None:
            for person in self.others.values():
                person.waiting.clear()
            return
        size = FRAME * 2 * self.speaker_channels
        while self.speaker.bufferSize() - self.speaker.bytesFree() < 2 * size and self.speaker.bytesFree() >= size:
            parts = []
            for user_id, person in self.others.items():
                if not person.waiting:
                    person.playing = False
                elif len(person.waiting) >= START_FRAMES:
                    person.playing = True
                if person.playing:
                    samples = person.waiting.popleft()
                    if max(samples) > 500:
                        person.loud_at = monotonic()
                    parts.append(person.limiter.apply(samples, self.settings["volumes"].get(user_id, 100)))
            if not parts:
                return
            mixed = self.limiter.apply(mix(parts), 100)  # several people together shouldn't be too loud either
            self.speaker_data.write(to_device(mixed, self.speaker_channels))

    @Slot(bool)
    def mute(self, on):
        self.muted = on

    @Slot(str)
    def told(self, text):
        self.last_heard = monotonic()
        try:
            message = json.loads(text)
            kind = message["type"]
            if kind == "people":
                self.use_opus = self.encoder is not None and all(person.get("opus") for person in message["people"])
                self.listed = {str(person["id"]): base64.b64decode(person["screen"])
                               for person in message["people"] if person.get("screen")}
                self.meet({str(person["id"]): base64.b64decode(person["session"]) for person in message["people"]})
                self.show_screens()
            elif kind == "ended":
                self.finish(str(message.get("reason")))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            pass

    def meet(self, sessions):
        """Takes the list of who's in the call now."""
        if self.over:
            return
        if sessions.get(self.my_id) != self.session or any(len(session) != 32 for session in sessions.values()) or (
                not self.group and len(sessions) > 2):
            raise ValueError("That isn't this call")
        gathering = Gathering(self.secret, self.call_id, self.my_id, self.private, sessions, self.group)
        self.now = self.gatherings.setdefault(gathering.tag, gathering)
        if len(self.gatherings) > MAX_LISTS:
            self.finish("lost")
            return
        others = {}
        for user_id, session in sessions.items():
            if user_id == self.my_id:
                continue
            person = self.others.get(user_id)
            others[user_id] = person if person and person.session == session else _Person(session)
        self.others = others
        if self.sharing:
            self.tell_about_screen()
        if others and not self.open_now:  # someone's here to talk to
            self.open_now = True
            self.open_devices()
            self.player.start(10)
        self.people.emit(list(sessions))

    @Slot()
    def check(self):
        now = monotonic()
        if now - self.last_heard > SILENT_SECONDS:
            self.finish("lost")
            return
        if self.sharing and now - self.told_at > SCREEN_SECONDS:
            self.tell_about_screen()
        heard = {user_id for user_id, person in self.others.items() if now - person.loud_at < 0.4}
        if heard != self.heard:
            self.heard = heard
            self.speaking.emit(heard)

    @Slot()
    def lost(self):
        self.finish("lost")

    @Slot()
    def hang_up(self):
        if not self.over and self.connected:
            self.socket.sendTextMessage("bye")
            self.socket.flush()
        self.finish("hung up")

    def finish(self, reason):
        if self.over:
            return
        self.over = True
        self.timer.stop()
        self.player.stop()
        for device in (self.mic, self.speaker):
            if device is not None:
                device.stop()
        self.socket.close()
        self.ended.emit(reason)
        QTimer.singleShot(200, QThread.currentThread().quit)  # once the goodbye has been sent


class Voice(QObject):
    """One call's sound, used from the window. ended is always the last thing it says, with why:
    "declined", "no answer", "hung up", "dropped" if the last other person lost their connection, "lost" if
    you did, "elsewhere" if you're in it on another device, or "busy" if you're in another call."""
    people = Signal(object)  # the user IDs of everyone in the call, including you
    screens = Signal(object)  # user ID -> session, for everyone who's sharing their screen
    speaking = Signal(object)  # the user IDs of the others who are talking
    ended = Signal(str)
    problem = Signal(str)
    _mute = Signal(bool)
    _adjust = Signal(object)
    _hang_up = Signal()
    _running = set()  # keeps them alive until their thread is done

    def __init__(self, server, token, call_id, my_id, secret, group, settings):
        super().__init__()
        url = server.replace("http", "ws", 1) + f"/calls/{call_id}"
        self.worker = QThread()
        self.engine = _Engine(url, token, call_id, my_id, secret, group, settings)
        self.engine.moveToThread(self.worker)
        self.engine.people.connect(self.people)
        self.engine.screens.connect(self.screens)
        self.engine.speaking.connect(self.speaking)
        self.engine.ended.connect(self.ended)
        self.engine.problem.connect(self.problem)
        self._mute.connect(self.engine.mute)
        self._adjust.connect(self.engine.adjust)
        self._hang_up.connect(self.engine.hang_up)
        self.worker.started.connect(self.engine.begin)
        self.worker.finished.connect(self.engine.deleteLater)
        self.worker.finished.connect(self.done)
        Voice._running.add(self)
        self.worker.start()

    def mute(self, on):
        self._mute.emit(on)

    def adjust(self, **changes):
        """Changes devices or volumes, see _Engine.settings. screen is the session of your shared screen, or None."""
        self._adjust.emit(changes)

    def hang_up(self, wait=False):
        """wait is for when the app is closing, so the others hear about it first."""
        self._hang_up.emit()
        if wait:
            self.worker.wait(1500)

    @Slot()
    def done(self):
        self.worker.wait()
        Voice._running.discard(self)