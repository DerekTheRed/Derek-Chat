"""Hearing about changes right away."""
import json

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

import backend
from ui.multimedia import QWebSocket


class LiveUpdates(QObject):
    """Hears from the server as soon as something changes, instead of having to keep asking."""
    changed = Signal()
    typing = Signal()  # someone started or stopped
    connected = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.on = self.wanted = False
        self.wait = 2  # seconds until the next try. Longer each time it fails
        self.socket = QWebSocket(parent=self)
        self.socket.connected.connect(self.introduce)
        self.socket.textMessageReceived.connect(self.heard)
        self.socket.disconnected.connect(self.lost)
        self.again = QTimer(self)
        self.again.setSingleShot(True)
        self.again.timeout.connect(self.connect_now)

    def start(self):
        if not self.wanted:
            self.wanted = True
            self.connect_now()

    def connect_now(self):
        if self.wanted:
            self.socket.abort()
            # Also covers a connection that never opens or closes, which wouldn't tell us anything
            self.again.start(self.wait * 1000 + 10000)
            self.socket.open(QUrl(backend.SERVER.replace("http", "ws", 1) + "/live"))

    def introduce(self):
        self.again.stop()
        self.socket.sendTextMessage(json.dumps({"token": backend.TOKEN}))
        self.on = True
        self.connected.emit(True)

    def heard(self, text):
        self.wait = 2
        (self.typing if backend.heard_typing(text) else self.changed).emit()

    def say(self, text):
        if self.on:
            self.socket.sendTextMessage(text)

    def lost(self):
        if self.on:
            self.on = False
            self.connected.emit(False)
        if self.wanted:
            self.again.start(self.wait * 1000)
            self.wait = min(self.wait * 2, 60)

    def stop(self):
        self.wanted = False
        self.again.stop()
        self.socket.abort()
