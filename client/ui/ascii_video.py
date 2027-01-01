"""The animation you see when no chat is open."""
import json
import re
from functools import lru_cache
from time import monotonic

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import QWidget

from paths import ASSETS

ASCII_DIR = ASSETS / "rotation_ascii"  # made by generate_ascii.py
ANSI = re.compile(r"\x1b\[([0-9;]*)m|([^\x1b]+)")


@lru_cache(maxsize=None)  # each frame is only read once, and both pages share them
def ascii_frame(path):
    """One frame as a list of (row, column, color, text)."""
    pieces = []
    for row, text in enumerate(path.read_text(encoding="ascii").splitlines()):
        column, color = 0, "#ffffff"
        for code, run in ANSI.findall(text):
            if run:
                if run.strip():
                    pieces.append((row, column, color, run))
                column += len(run)
            elif code.startswith("38;2;"):
                color = "#{:02x}{:02x}{:02x}".format(*map(int, code.split(";")[2:5]))
    return pieces


class AsciiVideo(QWidget):
    """Loops the frames in ASCII_DIR, in the same text as the messages. Stays empty if they aren't there."""

    def __init__(self):
        super().__init__()
        self.frames = sorted((ASCII_DIR / "frames").glob("frame_*.ans"))
        try:
            meta = json.loads((ASCII_DIR / "meta.json").read_text())
            self.fps, self.cols, self.rows = float(meta["fps"]), int(meta["cols"]), int(meta["rows"])
            if min(self.fps, self.cols, self.rows) <= 0:
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError):
            self.frames, self.fps = [], 1
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.update)

    def showEvent(self, event):
        super().showEvent(event)
        if self.frames:
            self.timer.start(max(1, round(1000 / self.fps)))

    def hideEvent(self, event):  # uses nothing once you're logged in
        super().hideEvent(event)
        self.timer.stop()

    def paintEvent(self, event):
        if not self.frames:
            return
        # Going by the clock keeps the speed right, and the two pages in step
        path = self.frames[int(monotonic() * self.fps) % len(self.frames)]
        try:
            pieces = ascii_frame(path)
        except (OSError, ValueError):  # a missing or damaged frame is skipped
            return
        metrics = QFontMetricsF(self.font())  # from STYLE, exactly like a message
        cell_width, cell_height = metrics.horizontalAdvance("M"), round(metrics.height())
        width, height = self.cols * cell_width, self.rows * cell_height
        # Real size, or smaller if there are too many characters to fit
        scale = min(1, self.width() / width, self.height() / height)
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.translate(round((self.width() - width * scale) / 2), round((self.height() - height * scale) / 2))
        p.scale(scale, scale)
        p.setFont(self.font())
        for row, column, color, text in pieces:
            p.setPen(QColor(color))
            p.drawText(QPointF(column * cell_width, row * cell_height + round(metrics.ascent())), text)
        p.end()
