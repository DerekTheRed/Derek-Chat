"""The sound that goes with a shared screen: catching what the computer is playing, and playing it for viewers."""
import json
import os
import shutil
import subprocess
import sys
import threading
from array import array
from collections import deque

from PySide6.QtCore import QObject, Qt, QTimer

from media import opus, voice

CHANNELS = 2
BITRATE = 128000  # good enough for music
PIECE = opus.FRAME * CHANNELS * 2  # bytes in 40 ms


def can_catch():
    """Only Linux lets an app listen to other apps one by one. That matters because the call itself has to
    be left out, or everyone would hear themselves."""
    return sys.platform.startswith("linux") and bool(shutil.which("pactl") and shutil.which("parec")) and bool(opus.load())


def other_apps(listing, me):
    """The IDs of everything that's playing, except this app. listing is what pactl says."""
    found = set()
    for stream in json.loads(listing):
        if str(stream.get("properties", {}).get("application.process.id")) != str(me):
            found.add(int(stream["index"]))
    return found


class Mixer:
    """Puts several apps' sound together. Each one arrives in its own time."""

    def __init__(self):
        self.waiting = {}  # ID -> bytes that haven't been used yet

    def add(self, name, data):
        kept = self.waiting.setdefault(name, bytearray())
        kept += data
        if len(kept) > PIECE * 6:  # fell behind, so skip ahead
            del kept[:len(kept) - PIECE * 2]

    def take(self):
        """The next piece, or None if there isn't enough yet."""
        ready = [name for name, data in self.waiting.items() if len(data) >= PIECE]
        # Waits a moment for the ones that are nearly there, but not for ones that stopped
        if not ready or len(ready) < sum(map(bool, self.waiting.values())) and \
                max(len(self.waiting[name]) for name in ready) < PIECE * 2:
            return None
        parts = []
        for name in ready:
            parts.append(array("h", bytes(self.waiting[name][:PIECE])))
            del self.waiting[name][:PIECE]
        return voice.mix(parts)


class ComputerSound(QObject):
    """Catches what every other app is playing. heard(samples) gets each piece. The programs that do it are run by
    Python instead of Qt, because Qt could crash the whole app when they were stopped."""

    def __init__(self, parent, heard):
        super().__init__(parent)
        self.heard, self.mixer, self.listeners = heard, Mixer(), {}
        self.lock = threading.Lock()  # for the mixer and the listeners, which the threads below also use
        self.over = threading.Event()
        threading.Thread(target=self.look, daemon=True).start()
        self.mixing = QTimer(self)
        self.mixing.timeout.connect(self.mix)
        self.mixing.start(10)

    def look(self):
        """In a thread of its own. Keeps looking, for apps that start playing later."""
        while not self.over.is_set():
            try:
                listing = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5).stdout
                playing = other_apps(listing, os.getpid())
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as error:
                print(f"Couldn't tell which apps are playing sound: {error!r}")
            else:
                with self.lock:
                    known = set(self.listeners)
                for name in playing - known:
                    self.listen(name)
                for name in known - playing:
                    self.forget(name)
            self.over.wait(1.5)

    def listen(self, name):
        try:
            process = subprocess.Popen(
                ["parec", f"--monitor-stream={name}", "--raw", "--format=s16le", f"--rate={opus.RATE}",
                 f"--channels={CHANNELS}", "--latency-msec=30", "--client-name=Derek Chat"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        except OSError as error:
            print(f"Couldn't catch an app's sound: {error}")
            return
        with self.lock:
            over = self.over.is_set()
            if not over:
                self.listeners[name] = process
        if over:  # it was stopped in the meantime
            process.kill()
        threading.Thread(target=self.read, args=(name, process), daemon=True).start()

    def read(self, name, process):
        """In a thread for each app, until it's forgotten."""
        with process:
            while data := process.stdout.read(PIECE):
                with self.lock:
                    if self.listeners.get(name) is not process:
                        break
                    self.mixer.add(name, data)
            process.kill()

    def forget(self, name):
        with self.lock:
            process = self.listeners.pop(name, None)
            self.mixer.waiting.pop(name, None)
        if process:
            process.kill()  # which ends its thread

    def mix(self):
        while True:
            with self.lock:
                samples = self.mixer.take()
            if samples is None:
                return
            self.heard(samples)

    def stop(self):
        self.over.set()
        self.mixing.stop()
        with self.lock:
            names = list(self.listeners)
        for name in names:
            self.forget(name)


class Player(QObject):
    """Plays a stream's sound, at the volume you chose, and never dangerously loud."""

    def __init__(self, parent, speaker, volume):
        super().__init__(parent)
        self.volume = volume
        self.decoder = opus.Decoder(channels=CHANNELS)
        self.waiting, self.playing, self.limiter = deque(), False, voice.Limiter()
        device = voice.find_device(False, speaker)
        self.output = self.data = None
        found = voice.pick_format(device, (2, 1))
        if found:
            choice, self.channels = found
            self.output = voice.QAudioSink(device, choice, self)
            self.output.setBufferSize(opus.FRAME * 2 * self.channels * 5)
            self.data = self.output.start()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.play)
        self.timer.start(10)

    def hear(self, data):
        samples = self.decoder.decode(data)
        if samples is not None:
            self.waiting.append(samples)
            while len(self.waiting) > voice.MAX_FRAMES:
                self.waiting.popleft()

    def play(self):
        if self.data is None:
            self.waiting.clear()
            return
        size = opus.FRAME * 2 * self.channels
        while self.output.bufferSize() - self.output.bytesFree() < 2 * size and self.output.bytesFree() >= size:
            if not self.waiting:
                self.playing = False
            elif len(self.waiting) >= voice.START_FRAMES:
                self.playing = True
            if not self.playing:
                return
            samples = self.limiter.apply(self.waiting.popleft(), self.volume)
            self.data.write(samples.tobytes() if self.channels == 2 else voice.from_device(samples.tobytes(), 2).tobytes())

    def stop(self):
        self.timer.stop()
        if self.output:
            self.output.stop()