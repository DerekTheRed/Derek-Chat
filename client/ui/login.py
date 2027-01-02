"""Logging in and creating an account."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

import backend
from backend import login, signup
from ui.ascii_video import AsciiVideo
from ui.icons import icon_button
from ui.pages import ClientPages
from ui.style import FOOTER, SIDEBAR
from ui.widgets import build_page, CheckBox, line, note, push, status_room

ERROR_ROOM = 48  # space for errors on the login page, which is three lines


class AuthPage(QFrame, ClientPages):
    """The login page, or the almost identical account creation page."""

    def __init__(self, creating, on_done, on_switch, on_quit):
        super().__init__()
        self.setObjectName("login")
        self.creating = creating
        self.on_done = on_done
        heading = "Create account" if creating else "Log in"

        self.server = QLineEdit(backend.SERVER, placeholderText="Server address")
        self.server.setCursorPosition(0)  # show the start of a long address
        self.username = QLineEdit(placeholderText="Username")
        self.password = QLineEdit(placeholderText="Password")
        self.confirm = QLineEdit(placeholderText="Confirm password")
        fields = [self.server, self.username, self.password]
        if creating:
            fields.append(self.confirm)

        show = CheckBox("Show password")
        show.toggled.connect(self.show_password)
        self.show_password(False)

        button = QPushButton("Create account" if creating else "Log in", objectName="send")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(self.submit)

        switch = QPushButton("Log in instead" if creating else "Create account instead", objectName="link")
        switch.setCursor(Qt.PointingHandCursor)
        switch.clicked.connect(on_switch)

        box = QWidget(objectName="box")
        box.setFixedWidth(SIDEBAR - 40)
        form = QVBoxLayout(box)
        form.setSpacing(8)
        form.setContentsMargins(0, 0, 0, 0)
        form.addSpacing(ERROR_ROOM)  # as much as there is for errors, so the rest is centered
        form.addWidget(QLabel(heading, objectName="heading"), alignment=Qt.AlignHCenter)
        form.addSpacing(16)
        for field in fields:
            field.returnPressed.connect(self.submit)
            form.addWidget(field)
        form.addSpacing(4)
        form.addWidget(show)
        form.addSpacing(12)
        form.addWidget(button)
        form.addWidget(switch)
        self.error = note(kind="error")
        form.addWidget(status_room(self.error, ERROR_ROOM))

        # Laid out like the main window: a side panel with a bar at the bottom, and pages on the right
        gear = icon_button("gear", "Settings")
        gear.clicked.connect(lambda: self.open_page(1))
        footer = QWidget(objectName="box")
        footer.setFixedHeight(FOOTER)
        buttons = QHBoxLayout(footer)
        buttons.setContentsMargins(12, 0, 12, 0)
        buttons.addWidget(gear)
        buttons.addStretch()
        buttons.addWidget(QLabel("Est. 2026", objectName="muted"))
        panel = QFrame(objectName="panel")
        panel.setFixedWidth(SIDEBAR)
        side = QVBoxLayout(panel)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        side.addWidget(box, 1, Qt.AlignCenter)
        side.addWidget(line())
        side.addWidget(footer)

        self.area = QStackedWidget()
        self.area.addWidget(AsciiVideo())
        self.area.addWidget(build_page("Settings", [
            [push("Client settings", self.open_client),
             push("Client info", lambda: self.open_page(3))],
            [push("About", lambda: self.open_page(5))],
            [push("Quit", on_quit)],
        ], lambda: self.open_page(0)))
        self.area.addWidget(self.client_page(lambda: self.open_page(1), self.open_audio))
        self.area.addWidget(self.client_info_page(lambda: self.open_page(1)))
        self.area.addWidget(self.audio_page(self.open_client))
        self.area.addWidget(self.about_page(lambda: self.open_page(1)))
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(panel)
        root.addWidget(line(vertical=True))
        root.addWidget(self.area, 1)

    def open_client(self):
        self.show_client_settings()
        self.open_page(2)

    def open_audio(self):
        self.audio_settings.load()
        self.open_page(4)

    def show_password(self, visible):
        mode = QLineEdit.Normal if visible else QLineEdit.Password
        self.password.setEchoMode(mode)
        self.confirm.setEchoMode(mode)

    def submit(self):
        username = self.username.text().strip()
        password = self.password.text()
        server = self.server.text().strip()
        if not server:
            error = "Enter a server address"
        elif not (username and password):
            error = "Enter a username and password"
        elif self.creating and len(password) < 8:
            error = "Passwords must be at least 8 characters"
        elif self.creating and password != self.confirm.text():
            error = "Passwords don't match"
        else:
            error = backend.set_server(server) or (signup if self.creating else login)(username, password)
        if error:
            self.error.setText(error)
        else:
            self.on_done()
