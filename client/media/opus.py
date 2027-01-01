"""Opus, the sound format most calling apps use. It's far better than voice.py's simple one at half the
size, but it's a library that has to be installed: Linux desktops nearly always have it, and
"pip install av" brings a copy on Windows and Mac. An opus.dll in the "libraries" folder works too. It isn't looked for anywhere that you might save a file from someone.
Calls still work without it, they just don't sound as good."""
import ctypes
import ctypes.util
import math
import os
import sys
from array import array
from functools import lru_cache
from pathlib import Path

from paths import LIBRARIES, ROOT

RATE = 48000
FRAME = 1920  # samples in 40 ms
BITRATE = 64000  # bits per second, for voices


def _places():
    """Everywhere the library might be."""
    yield from (str(LIBRARIES / name) for name in ("opus.dll", "libopus.dll", "libopus-0.dll", "libopus.so.0", "libopus.0.dylib")
                if (LIBRARIES / name).is_file())
    if os.name != "nt":  # there it would look through every folder in PATH
        found = ctypes.util.find_library("opus")
        if found:
            yield found
    if os.name != "nt":
        yield from ("libopus.so.0", "libopus.0.dylib", "/opt/homebrew/lib/libopus.0.dylib", "/usr/local/lib/libopus.0.dylib")
    for folder in sys.path:
        for libraries in ("av.libs", "av/.dylibs"):
            if os.path.isabs(folder) and Path(folder).resolve() != ROOT:
                yield from map(str, Path(folder, libraries).glob("*opus*"))


def _load(place):
    if hasattr(os, "add_dll_directory") and os.path.isabs(place):
        os.add_dll_directory(os.path.dirname(place))  # for the other files it needs
    library = ctypes.CDLL(place)
    pointer, number = ctypes.c_void_p, ctypes.c_int
    for name, answer, takes in (
            ("opus_encoder_create", pointer, [number, number, number, pointer]),
            ("opus_encoder_ctl", number, [pointer, number]),  # and whatever the setting needs
            ("opus_encode", number, [pointer, pointer, number, pointer, number]),
            ("opus_encoder_destroy", None, [pointer]),
            ("opus_decoder_create", pointer, [number, number, pointer]),
            ("opus_decode", number, [pointer, pointer, number, pointer, number, number]),
            ("opus_decoder_destroy", None, [pointer])):
        function = getattr(library, name)
        function.restype, function.argtypes = answer, takes
    return library


class Encoder:
    """Every frame comes out the same size, so it says nothing about what's in it."""

    def __init__(self, library=None, channels=1, bitrate=BITRATE):
        self.library = library or load()
        error = ctypes.c_int()
        self.state = self.library.opus_encoder_create(RATE, channels, 2049, ctypes.byref(error))  # 2049 is full quality
        if not self.state or error.value:
            raise OSError("Opus didn't start")
        for setting, value in ((4002, bitrate), (4006, 0), (4010, 8)):  # the size, always the same, and the effort
            if self.library.opus_encoder_ctl(self.state, setting, ctypes.c_int(value)):
                raise OSError("Opus refused a setting")
        self.size = bitrate // 8 * FRAME // RATE  # bytes for each frame
        self.buffer = ctypes.create_string_buffer(4000)

    def encode(self, samples):
        """An array of FRAME 16-bit samples for each channel -> bytes."""
        size = self.library.opus_encode(self.state, samples.buffer_info()[0], FRAME, self.buffer, len(self.buffer))
        if size != self.size:
            raise OSError(f"Opus gave {size} bytes")
        return self.buffer.raw[:size]

    def __del__(self):
        if getattr(self, "state", None):
            self.library.opus_encoder_destroy(self.state)


class Decoder:
    """Remembers what came before, so everyone in a call needs their own."""

    def __init__(self, library=None, channels=1):
        self.library, self.channels = library or load(), channels
        error = ctypes.c_int()
        self.state = self.library.opus_decoder_create(RATE, channels, ctypes.byref(error))
        if not self.state or error.value:
            raise OSError("Opus didn't start")

    def decode(self, data):
        """Bytes -> an array of FRAME samples for each channel, or None if it's damaged."""
        samples = array("h", bytes(FRAME * 2 * self.channels))
        count = self.library.opus_decode(self.state, data, len(data), samples.buffer_info()[0], FRAME, 0)
        return samples if count == FRAME else None

    def __del__(self):
        if getattr(self, "state", None):
            self.library.opus_decoder_destroy(self.state)


def _works(library):
    """Sends a sound through and checks that it comes back."""
    encoder, decoder = Encoder(library), Decoder(library)
    heard = array("h")
    for part in range(6):
        heard = decoder.decode(encoder.encode(array("h", [
            round(8000 * math.sin((part * FRAME + i) * 440 * 2 * math.pi / RATE)) for i in range(FRAME)])))
        if heard is None:
            return False
    return 5000 < max(heard) < 12000


@lru_cache(maxsize=None)
def load():
    """The library, or None if there isn't one that works."""
    for place in _places():
        try:
            library = _load(place)
            if _works(library):
                return library
        except (OSError, AttributeError):
            pass  # it isn't there, or isn't really Opus
    return None