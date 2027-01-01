"""Derek Chat. Run this to open it."""
import ctypes
import faulthandler
import hashlib
import os
import sys
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

import backend
from paths import ASSETS, ROOT
from ui.images import app_icon
from ui.main_window import MainWindow
from ui.style import EMOJI_FONT, FONT, OWN_EMOJIS, STYLE


class App(QApplication):
    quitting = False  # True once it's really closing, not just going to the tray

    def event(self, event):
        if event.type() == QEvent.Quit:  # like Command-Q on a Mac
            self.quitting = True
        return super().event(event)


def use_system_file_picker():
    """On Linux, Qt draws its own file picker unless it's told to ask the desktop for one.
    Windows and Mac already use the system's."""
    if not sys.platform.startswith("linux"):
        return
    folders = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    # Only if the desktop has that service, or the picker might never open
    if any(Path(folder, "dbus-1/services/org.freedesktop.portal.Desktop.service").exists()
           and any(Path(folder, "xdg-desktop-portal/portals").glob("*.portal"))
           for folder in folders.split(":") if folder):
        os.environ.setdefault("QT_QPA_PLATFORMTHEME", "xdgdesktopportal")


def instance_name():
    """What copies of this app in the same folder find each other by. Nobody else on this computer should be able to
    use it first, or the app would think it's already open."""
    # Copies in different folders have their own accounts, so they can run side by side
    name = "derekchat-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
    private = os.environ.get("XDG_RUNTIME_DIR")
    if sys.platform.startswith("linux") and private and Path(private).is_dir():
        return str(Path(private) / name)  # a folder that only you can use
    if sys.platform == "win32":  # everyone shares the same names there, so it has to be one they can't guess
        secret = backend.DATA / "instance.txt"
        try:
            if not secret.exists():
                backend.write_private(secret, os.urandom(16).hex())
            return f"derekchat-{secret.read_text().strip()}"
        except OSError as error:
            print(f"Couldn't save {secret.name}: {error}")
    return name


def already_running(name):
    """If this app is already open, asks that copy to show itself and returns True."""
    if sys.platform == "win32":  # lets the other copy come to the front
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(500):
        return False
    socket.waitForDisconnected(2000)  # it hangs up once it has noticed
    return True


if __name__ == "__main__":
    if sys.platform == "win32":  # otherwise the taskbar shows Python's icon
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p("DerekChat"))
    use_system_file_picker()  # has to come before the app is made
    try:  # if Python or Qt crashes, this says where. It only has the names of functions, nothing from your chats
        crash_log = open(backend.DATA / "crash.log", "a")
        faulthandler.enable(crash_log)
    except OSError as error:
        print(f"Couldn't open crash.log: {error}")
    app = App(["derek-chat", *sys.argv[1:]])  # the name is how some Linux desktops match the window to its icon
    app.setQuitOnLastWindowClosed(False)  # it keeps running in the background
    app.setDesktopFileName("derek-chat")  # matches derek-chat.desktop, for the icon on Linux
    instance = instance_name()
    if already_running(instance):
        sys.exit(0)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)  # only you can reach it
    QLocalServer.removeServer(instance)  # left behind if it crashed
    server.listen(instance)
    app.setWindowIcon(app_icon())
    app.setStyle("Fusion")  # avoids the system's own selection highlight
    for font_file in ASSETS.rglob("*.ttf"):
        if "Emoji" not in font_file.name or OWN_EMOJIS:
            QFontDatabase.addApplicationFont(str(font_file))
    # Newer versions of Qt can be told outright which font to use for emojis
    if hasattr(QFontDatabase, "setApplicationEmojiFontFamilies"):
        QFontDatabase.setApplicationEmojiFontFamilies([EMOJI_FONT])
    if FONT in QFontDatabase.families():
        app.setStyleSheet(STYLE)
    else:  # otherwise the emoji font would be used for everything, and its lines are very tall
        print(f"{FONT} isn't in the assets folder or installed, so your system's font is used instead")
        instead = QFontDatabase.systemFont(QFontDatabase.FixedFont).family()
        QFont.insertSubstitution(FONT, instead)
        app.setStyleSheet(STYLE.replace(FONT, instead))
    window = MainWindow()
    window.show()

    def opened_again():
        server.nextPendingConnection().deleteLater()  # hangs up
        window.show_window()

    server.newConnection.connect(opened_again)
    # Shutting down the computer has to really close it
    app.commitDataRequest.connect(lambda *_: setattr(app, "quitting", True))
    sys.exit(app.exec())
