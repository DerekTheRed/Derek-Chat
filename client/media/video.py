"""Real video for screens and cameras, made by ffmpeg. Without it, screen.py sends separate pictures
instead, which look worse and use far more data. Most Linux desktops already have ffmpeg, and
"pip install imageio-ffmpeg" brings a copy on any system."""
import os
import subprocess
import threading
from functools import lru_cache
from pathlib import Path
from queue import Empty, Queue

from paths import ROOT

FULL_COLOR, HALF_COLOR = 2, 1  # full keeps small colored text sharp. Half is what cameras use anyway
QUIET = ["-hide_banner", "-loglevel", "error"]


def _program():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        # Windows also looks in the folder the app was started from, where you might have saved a file from someone
        folders = [folder for folder in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(folder)]
        for folder in folders:
            if Path(folder).resolve() in (Path.cwd(), ROOT):
                continue
            for name in ("ffmpeg.exe",) if os.name == "nt" else ("ffmpeg",):
                if os.access(Path(folder, name), os.X_OK) and Path(folder, name).is_file():
                    return str(Path(folder, name))
        return None


def _start(arguments):
    return subprocess.Popen([_program(), *QUIET, *arguments], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _read(pipe, count):
    """Exactly that many bytes, or None if it ended."""
    data = bytearray(count)
    view, got = memoryview(data), 0
    while got < count:
        size = pipe.readinto(view[got:])
        if not size:
            return None
        got += size
    return data


class _Process:
    """An ffmpeg that's fed from one side while a thread reads the other."""

    def __init__(self, arguments, done):
        self.done, self.over = done, False
        self.process = _start(arguments)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self.read()
        except (OSError, ValueError):
            pass  # it was stopped
        except RuntimeError:  # what was listening is gone, which is only fine after stopping
            if not self.over:
                raise
        if not self.over:
            self.done()

    def write(self, data):
        try:
            view = memoryview(data)
            while view and not self.over:
                view = view[self.process.stdin.write(view):]
        except (OSError, ValueError):
            pass  # it stopped, which the reading side notices

    def stop(self):
        self.over = True
        self.process.kill()
        # In the background, because it can take a moment
        threading.Thread(target=self.process.communicate, daemon=True).start()


class Encoder(_Process):
    """Pictures in, video out. ready(first, data) gets each piece, from another thread. first is True for
    the one that a viewer has to start with. After that they need every piece."""

    def __init__(self, width, height, color, fps, megabits, ready, done=lambda: None, codec=None):
        self.ready = ready
        codec = codec or support()[0]
        options = ["-preset", "veryfast", "-tune", "zerolatency", "-crf", "20"] if codec == "libx264" else ["-b:v", f"{megabits}M"]
        super().__init__([
            "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
            "-an", "-c:v", codec, *options, "-maxrate", f"{megabits}M", "-bufsize", f"{megabits}M", "-g", "100000",
            "-bf", "0", "-pix_fmt", "yuv444p" if color == FULL_COLOR else "yuv420p",
            "-f", "flv", "-flvflags", "no_duration_filesize", "-flush_packets", "1", "-"], done)

    def read(self):
        """FLV is a list of tags with their size in front, so each piece is known to be complete right away."""
        pipe, start, first = self.process.stdout, _read(self.process.stdout, 13), True
        while start:
            head = _read(pipe, 11)
            tag = head and _read(pipe, int.from_bytes(head[1:4], "big") + 4)
            if not tag:
                return
            if head[0] == 9 and tag[1] == 1:  # a picture
                self.ready(first, bytes(start + head + tag if first else head + tag))
                first = False
            elif first:  # about the video, which has to come before the first picture
                start += head + tag


class Decoder(_Process):
    """The other way around. show(data) gets each picture as BGRA, from another thread."""

    def __init__(self, width, height, show, done=lambda: None):
        self.size, self.show = width * height * 4, show
        # The video comes from someone else, so nothing but the kind that's expected is let through
        super().__init__([
            "-protocol_whitelist", "pipe,fd", "-codec_whitelist", "h264,libopenh264", "-max_pixels", "2400000",
            "-probesize", "32", "-analyzeduration", "0", "-flags", "low_delay", "-f", "flv", "-i", "-",
            "-vf", f"scale={width}:{height}", "-pix_fmt", "bgra", "-f", "rawvideo", "-flush_packets", "1", "-"], done)

    def read(self):
        while True:
            picture = _read(self.process.stdout, self.size)
            if picture is None:
                return
            self.show(picture)


def _works(codec, color):
    """Sends a few pictures through and checks that they come back."""
    width, height, count, shown = 320, 240, 6, Queue()
    stopped = lambda: shown.put(None)  # so there's no waiting for something that already failed
    decoder = Decoder(width, height, shown.put, stopped)
    encoder = Encoder(width, height, color, 20, 4, lambda first, data: decoder.write(data), stopped, codec)
    try:
        for shade in range(count):
            encoder.write(bytes((40 * shade, 200, 90, 255)) * (width * height))
        for shade in range(count - 2):  # the last ones can still be on their way
            picture = shown.get(timeout=4)
            if picture is None:
                return False
            blue, green, red, _ = picture[:4]
            if abs(blue - 40 * shade) > 12 or abs(green - 200) > 12 or abs(red - 90) > 12:
                return False
        return True
    except (Empty, OSError):
        return False
    finally:
        encoder.stop()
        decoder.stop()


@lru_cache(maxsize=None)
def support():
    """(the best encoder that works, how good its colors can be), or (None, 0). Takes a moment the first time."""
    if _program():
        for codec, color in (("libx264", FULL_COLOR), ("libx264", HALF_COLOR), ("libopenh264", HALF_COLOR)):
            try:
                if _works(codec, color):
                    return codec, color
            except OSError:
                pass
    return None, 0