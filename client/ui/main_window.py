"""The app's window, its tray icon and its notifications."""
import hashlib
import html
import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import QApplication, QMenu, QStackedWidget, QStyle, QSystemTrayIcon

import backend
from backend import logout, resume_session
from media import sound
from paths import ASSETS
from ui.chat.window import ChatWindow
from ui.images import app_icon, avatar, encode_image
from ui.login import AuthPage
from ui.style import ICON

SOUND = ASSETS / "message.wav"  # for notifications on Linux


class MainWindow(QStackedWidget):
    """The one app window. It starts on the login page, then shows the chats."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Derek Chat")
        self.setFixedSize(760, 540)
        login_page = AuthPage(False, self.show_chats, lambda: self.switch_page(1), self.quit)
        signup_page = AuthPage(True, self.show_chats, lambda: self.switch_page(0), self.quit)
        self.addWidget(login_page)
        self.addWidget(signup_page)
        self.chats = None
        self.notified_chat = None  # the chat the newest notification is about
        self.pictures = tempfile.TemporaryDirectory(prefix="derek-chat-")  # only you can open it
        self.waiting = []  # Linux notifications that could still be clicked
        # Linux desktops have their own way to notify, which works without a tray
        self.notify_send = shutil.which("notify-send") if sys.platform.startswith("linux") else None
        self.tray = self.make_tray()
        if resume_session():
            self.show_chats()

    def make_tray(self):
        icon = app_icon()
        if icon.isNull():  # a tray icon with no picture would be invisible
            icon = self.style().standardIcon(QStyle.SP_MessageBoxInformation)
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("Derek Chat")
        self.tray_menu = QMenu()
        self.tray_menu.addAction("Open Derek Chat", self.show_window)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Quit", self.quit)
        tray.setContextMenu(self.tray_menu)
        tray.activated.connect(self.tray_clicked)
        tray.messageClicked.connect(self.notification_clicked)
        if QSystemTrayIcon.isSystemTrayAvailable():
            tray.show()
        return tray

    def tray_clicked(self, reason):
        # On a Mac, clicking opens the menu instead
        if reason == QSystemTrayIcon.Trigger and sys.platform != "darwin":
            self.show_window()

    def show_window(self):
        backend.set_away(False)
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        if self.chats:
            QTimer.singleShot(0, self.chats.refresh)

    def notify(self, name, chat_id, text, sound=True):
        if not backend.CLIENT["notifications"]:
            return
        self.notified_chat = chat_id
        self.show_notification(name, text, avatar(name))
        if self.notify_send:  # Windows and Mac make their own sound
            player = next(filter(None, map(shutil.which, ("pw-play", "paplay", "aplay"))), None)
            if sound and player and SOUND.exists() and backend.CLIENT["sound"]:
                QProcess.startDetached(player, [str(SOUND)])

    def picture_file(self, icon):
        """Saves a picture where Linux notifications can read it. Returns its path, or the app icon's."""
        data = encode_image(icon.pixmap(96, 96).toImage(), "PNG")
        # Named after what's in it, because desktops remember pictures by their path
        path = Path(self.pictures.name) / f"{hashlib.sha256(data).hexdigest()[:16]}.png"
        try:
            if not path.exists():
                path.write_bytes(data)
        except OSError:
            return ICON
        return path

    def show_notification(self, title, text, picture, clickable=True):
        if not self.notify_send:
            self.tray.showMessage(title, text, picture)
            return
        chat_id = self.notified_chat
        process = QProcess(self)

        def finished(code, status):
            clicked = b"default" in bytes(process.readAllStandardOutput())
            if process in self.waiting:
                self.waiting.remove(process)
            process.deleteLater()
            if clicked:
                self.notified_chat = chat_id
                self.notification_clicked()
            elif clickable and code != 0 and status == QProcess.NormalExit:
                self.show_notification(title, text, picture, False)  # an older version without clicking

        process.finished.connect(finished)
        self.waiting.append(process)
        if len(self.waiting) > 5:  # each one waits for a click, so don't let them pile up
            self.waiting[0].kill()
        path = self.picture_file(picture)
        # Desktops disagree on which of these is the main picture, so it gets both
        options = ["--app-name=Derek Chat", f"--icon={path}", f"--hint=string:image-path:{path.as_uri()}", "--hint=string:desktop-entry:derek-chat",
                   "--hint=boolean:suppress-sound:true"]  # notify() plays its own
        if clickable:
            options.append("--action=default=Open")
        # Linux notifications can contain formatting and links, so messages have to be escaped.
        # notify-send also gives backslashes a meaning of its own
        body = html.escape(text, quote=False).replace("\\", "\\\\")
        process.start(self.notify_send, [*options, "--", title, body])

    def notification_clicked(self):
        self.show_window()
        if self.chats and self.notified_chat is not None:
            self.chats.show_chat(self.notified_chat)

    def closeEvent(self, event):
        """Closing the window leaves the app running, if you're logged in and it can still reach you."""
        app = QApplication.instance()
        if app.quitting:
            event.accept()
        elif self.chats and backend.CLIENT["background"] and (QSystemTrayIcon.isSystemTrayAvailable() or self.notify_send):
            event.ignore()
            self.chats.viewer.finish()
            self.hide()
            backend.set_away(True)
        else:
            event.accept()
            self.quit()

    def quit(self):
        app = QApplication.instance()
        app.quitting = True
        if self.chats:
            self.chats.viewer.finish()
            self.chats.leave_call()
        self.tray.hide()
        QTimer.singleShot(0, app.quit)

    def switch_page(self, index):
        self.widget(index).server.setText(self.currentWidget().server.text())
        self.widget(index).area.setCurrentIndex(0)
        self.setCurrentIndex(index)

    def show_chats(self):
        for page in self.findChildren(AuthPage):
            for field in (page.username, page.password, page.confirm):
                field.clear()  # don't leave the password behind for after logout
            page.error.clear()
            page.server.setText(backend.SERVER)
            page.server.setCursorPosition(0)
        self.chats = ChatWindow(self.log_out, self.notify, self.quit)
        self.addWidget(self.chats)
        self.setCurrentWidget(self.chats)
        self.chats.input.setFocus()

    def log_out(self):
        if self.chats:
            self.chats.timer.stop()
            if self.chats.live:
                self.chats.live.stop()
            self.chats.viewer.finish()
            self.chats.leave_call()
            logout()
            self.removeWidget(self.chats)
            self.chats.deleteLater()
            self.chats = None
            self.setCurrentIndex(0)
