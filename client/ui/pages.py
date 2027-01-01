"""Which pages there are, and the ones that work without logging in."""
import platform
import sys

from PySide6 import __version__ as PYSIDE_VERSION
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

import backend
from media import voice
from ui.about import SECTIONS
from ui.widgets import build_page, card, CheckBox, DeviceSettings, hint, info_card, note, push

EMPTY, CHAT, NEW_CHAT, SETTINGS, INFO, RENAME, PASSWORD, SHOW_KEY, DELETE_ACCOUNT, DEVICES, NEW_GROUP, MEMBERS_PAGE, MUTE, ACCOUNT, CLIENT, SERVER, ACCOUNT_INFO, CLIENT_INFO, ACCOUNT_KEY, UNLOCK, CALL, BLOCKED_USERS, PRIVACY_PAGE, AUDIO_PAGE, CALL_MENU, NOTICE_PAGE, ABOUT = range(27)  # what the right side is showing


class ClientPages:
    """Settings pages about this device. They work without being logged in, so the login page has
    them too. Whatever uses this needs self.area, a QStackedWidget."""

    def open_page(self, index):
        self.area.setCurrentIndex(index)
        self.area.currentWidget().setFocus()  # so Escape works right away

    def switches(self, names, action):
        """Check boxes for settings. names is {setting: text}, and action gets (setting, on)."""
        boxes = {}
        for setting, text in names.items():
            boxes[setting] = CheckBox(text)
            boxes[setting].setCursor(Qt.PointingHandCursor)
            # clicked only fires for real clicks, not when the app sets it
            boxes[setting].clicked.connect(lambda on, setting=setting: action(setting, on))
        return boxes

    def client_page(self, back, open_audio):
        """Settings for this device only."""
        names = {"notifications": "Show notifications", "message_text": "Show messages in notifications"}
        if sys.platform.startswith("linux"):  # elsewhere the system decides
            names["sound"] = "Play notification sounds"
        self.client_boxes = self.switches(names, self.change_client_setting)
        background = self.switches({"background": "Keep running in the background"}, self.change_client_setting)
        hide = self.switches({"hide_address": "Hide server address in the sidebar"}, self.change_client_setting)
        self.other_boxes = {**background, **hide}
        self.show_client_settings()
        self.client_status = note(kind="error")
        audio = [[push("Audio and camera", open_audio)]] if voice.AVAILABLE else []
        return build_page("Client settings", [
            [note(f"Derek Chat version {backend.VERSION}\nThese settings only affect this device.")],
            [card(*self.client_boxes.values()),
             card(*background.values(), hint("You only get notifications while Derek Chat is running.")),
             card(*hide.values())],
            *audio,
        ], back, self.client_status)

    def audio_page(self, back):
        """What calls use, for changing it while you're not in one."""
        self.audio_settings = DeviceSettings(wide=False)
        return build_page("Audio and camera", [
            [note("These settings are for calls, and only affect this device.")], [self.audio_settings]], back)

    def show_client_settings(self):
        for setting, box in {**self.client_boxes, **self.other_boxes}.items():
            box.setChecked(backend.CLIENT[setting])
        self.enable_client_boxes()

    def change_client_setting(self, setting, on):
        self.client_status.setText(backend.set_client_setting(setting, on) or "")
        self.enable_client_boxes()
        if hasattr(self, "my_server"):  # there isn't one on the login page
            self.show_my_name()

    def enable_client_boxes(self):
        """The other notification settings do nothing while notifications are off."""
        for setting, box in self.client_boxes.items():
            box.setEnabled(setting == "notifications" or backend.CLIENT["notifications"])

    def client_info_page(self, back, *groups, names=(), status=None):
        """What the app is running on. names adds more lines, to fill in through self.client_values."""
        frame, self.client_values = info_card(("Device", "System", "Python", "PySide6", *names))
        device, _, system = backend.device_name().rpartition(" (")
        for name, value in {"Device": device or "Unknown", "System": system.rstrip(")"),
                            "Python": platform.python_version(), "PySide6": PYSIDE_VERSION}.items():
            self.client_values[name].setText(value if len(value) <= 28 else value[:27] + "…")
        return build_page("Client info", [[frame], *groups], back, status)

    def about_page(self, back):
        """What the server can and can't do. The text is in about.py."""
        rows = QWidget()
        column = QVBoxLayout(rows)
        column.setContentsMargins(0, 0, 8, 0)  # room for the scroll bar
        column.setSpacing(8)
        for title, points in SECTIONS.items():
            lines = []
            for point in points:
                line = QHBoxLayout()
                line.setSpacing(8)
                text = hint(point)
                text.setObjectName("about")
                line.addWidget(QLabel("•", objectName="about"), 0, Qt.AlignTop)
                line.addWidget(text, 1)
                lines.append(line)
            column.addWidget(card(QLabel(title, objectName="title"), *lines))
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedHeight(360)
        scroll.setWidget(rows)
        return build_page("About", [[note(f"Derek Chat version {backend.VERSION}")], [scroll]], back, width=460)
