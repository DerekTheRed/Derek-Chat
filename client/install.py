"""Installs Derek Chat for you on Windows or Linux, so it opens from the Start menu or app list. Run it again from a
newer copy to update, or with --uninstall to remove it. It doesn't need an administrator."""
import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

NAME, WINDOWS = "Derek Chat", sys.platform == "win32"
SOURCE = Path(__file__).resolve().parent
CODE = ["backend", "media", "ui", "utils", "main.py", "paths.py", "install.py", "requirements.txt"]
EXTRAS = ["assets", "libraries"]  # these don't come with the code, so an update without them keeps the old ones
PROGRAM_FOLDER = "python"  # the installed app's own Python packages
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\DerekChat"

if WINDOWS:
    TARGET = Path(os.environ["LOCALAPPDATA"], NAME)
    SHORTCUT = Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs", f"{NAME}.lnk")
    PYTHON, WINDOWLESS = (TARGET / PROGRAM_FOLDER / "Scripts" / name for name in ("python.exe", "pythonw.exe"))
else:
    SHARE = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    TARGET = SHARE / "derek-chat"
    SHORTCUT = SHARE / "applications/derek-chat.desktop"
    PYTHON = WINDOWLESS = TARGET / PROGRAM_FOLDER / "bin/python"

# Run by the installed Python, because this one might not have PySide6. Prints a PNG of the icon at one size
SHRINK_ICON = """
import sys
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage
size = int(sys.argv[2])
image = QImage(sys.argv[1]).convertToFormat(QImage.Format_ARGB32)
image = image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
image = image.copy((image.width() - size) // 2, (image.height() - size) // 2, size, size)
buffer = QBuffer()
buffer.open(QIODevice.WriteOnly)
image.save(buffer, "PNG")
sys.stdout.buffer.write(bytes(buffer.data()))
"""
# The paths come from environment variables, so nothing in them can be taken for code
MAKE_SHORTCUT = """
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:DC_LINK)
$link.TargetPath = $env:DC_PROGRAM
$link.Arguments = '"' + $env:DC_MAIN + '"'
$link.WorkingDirectory = $env:DC_FOLDER
if ($env:DC_ICON) { $link.IconLocation = $env:DC_ICON }
$link.Save()
"""


class Problem(Exception):
    """Something to tell the user."""


def remove(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def copy(name):
    """Replaces something in the installed app. The old one is only removed once the new one is complete."""
    new, old = TARGET / f"{name}.new", TARGET / name
    remove(new)
    if (SOURCE / name).is_dir():
        shutil.copytree(SOURCE / name, new, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(SOURCE / name, new)
    remove(old)
    new.rename(old)


def check_closed():
    """Files can't be replaced while the installed app is using them."""
    running = False
    if WINDOWS:
        try:
            if WINDOWLESS.exists():
                open(WINDOWLESS, "r+b").close()  # Windows doesn't allow this while it's running
        except PermissionError:
            running = True
    else:
        main = os.fsencode(TARGET / "main.py")
        for process in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                running = running or main in process.read_bytes().split(b"\0")
            except OSError:
                pass  # it just closed, or it's someone else's
    if running:
        raise Problem(f"{NAME} is open. Quit it from Settings, then try again.")


def packages():
    """What requirements.txt asks for: what the app needs, then what it can do without."""
    needed, _, optional = (SOURCE / "requirements.txt").read_text(encoding="utf-8").partition("# These are optional")
    return [[name for name in (line.partition("#")[0].strip() for line in part.splitlines()) if name]
            for part in (needed, optional)]


def install_packages():
    """Gives the app its own copy of Python's packages, so nothing else on the computer can break it."""
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    try:
        found = subprocess.run([PYTHON, "-I", "-c", "import pip, sys; print('%d.%d' % sys.version_info[:2])"],
                               capture_output=True, text=True).stdout.strip()
    except OSError:
        found = None
    if found != version:  # it's new, or Python was updated since
        base = getattr(sys, "_base_executable", None) or sys.executable
        if subprocess.run([base, "-I", "-m", "venv", "--clear", TARGET / PROGRAM_FOLDER]).returncode:
            raise Problem("Python couldn't make a place for the app's packages. On Debian, Ubuntu and Mint, "
                          'run "sudo apt install python3-venv", then try again.')
    install = [PYTHON, "-I", "-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "--quiet"]
    needed, optional = packages()
    if subprocess.run([*install, *needed]).returncode:
        raise Problem("Couldn't download what the app needs. Check your internet connection. If that's fine, your "
                      f"version of Python ({version}) might be too old or too new for PySide6.")
    for name in optional:
        if subprocess.run([*install, name]).returncode:
            print(f"Couldn't install {name}. The app works without it.")


def copy_data():
    """Brings your accounts along the first time, because their keys are in the folder the app was used from."""
    if (TARGET / "data").exists() or not (SOURCE / "data/keys.json").exists():
        return False
    new = TARGET / "data.new"
    remove(new)
    # instance.txt is how a copy of the app recognizes itself, so they can't share one
    shutil.copytree(SOURCE / "data", new, ignore=shutil.ignore_patterns("instance.txt", "crash.log", "*.tmp"))
    new.rename(TARGET / "data")
    return True


def make_icon():
    """Windows needs its own kind of icon file. Returns where it is, or None."""
    picture, icon = TARGET / "assets/icon.png", TARGET / "icon.ico"
    if not picture.exists():
        return None
    images = []
    for size in (16, 24, 32, 48, 64, 256):
        made = subprocess.run([PYTHON, "-I", "-c", SHRINK_ICON, picture, str(size)], capture_output=True).stdout
        if not made.startswith(b"\x89PNG"):
            return None
        images.append((size, made))
    header, place = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for size, made in images:
        header += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(made), place)
        place += len(made)
    icon.write_bytes(header + b"".join(made for _, made in images))
    return icon


def name_shortcut():
    """Gives the shortcut the same ID that main.py gives the app, so that the taskbar knows they belong together."""
    class Guid(ctypes.Structure):
        _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    class Key(ctypes.Structure):
        _fields_ = [("group", Guid), ("number", ctypes.c_uint32)]

    class Value(ctypes.Structure):
        _fields_ = [("kind", ctypes.c_uint16), ("unused", ctypes.c_uint16 * 3), ("text", ctypes.c_wchar_p),
                    ("more", ctypes.c_void_p)]

    def guid(text):
        from uuid import UUID
        return Guid.from_buffer_copy(UUID(text).bytes_le)

    def call(number, *values):
        kinds = [ctypes.c_void_p] * (len(values) + 1)
        table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, *kinds)(table[number])(store, *values)

    ctypes.windll.ole32.CoInitialize(None)
    store = ctypes.c_void_p()
    interface = guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")  # IPropertyStore
    result = ctypes.windll.shell32.SHGetPropertyStoreFromParsingName(
        ctypes.c_wchar_p(str(SHORTCUT)), None, 2, ctypes.byref(interface), ctypes.byref(store))  # 2 is to change it
    if result or not store:
        return
    key = Key(guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), 5)  # System.AppUserModel.ID
    value = Value(kind=31, text="DerekChat")  # 31 is text
    if call(6, ctypes.addressof(key), ctypes.addressof(value)) >= 0:  # SetValue
        call(7)  # Commit
    call(2)  # Release


def add_to_windows(version):
    import winreg
    icon = make_icon()
    SHORTCUT.parent.mkdir(parents=True, exist_ok=True)
    powershell = Path(os.environ["SystemRoot"], "System32/WindowsPowerShell/v1.0/powershell.exe")
    places = {"DC_LINK": SHORTCUT, "DC_PROGRAM": WINDOWLESS, "DC_MAIN": TARGET / "main.py", "DC_FOLDER": TARGET,
              "DC_ICON": icon or ""}
    if subprocess.run([powershell, "-NoProfile", "-Command", MAKE_SHORTCUT],
                      env={**os.environ, **{name: str(place) for name, place in places.items()}}).returncode or not SHORTCUT.exists():
        raise Problem("The app was installed, but its Start menu shortcut couldn't be made.")
    try:
        name_shortcut()
    except (OSError, ValueError) as error:  # it still opens the app
        print(f"Couldn't finish the shortcut: {error}")
    # For the list of installed apps. The app's own Python can't be used, because it's one of the things to delete
    base = getattr(sys, "_base_executable", None) or sys.executable
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        for name, text in {"DisplayName": NAME, "DisplayVersion": version, "Publisher": NAME, "InstallLocation": str(TARGET),
                           "DisplayIcon": str(icon or WINDOWLESS),
                           "UninstallString": f'"{base}" "{TARGET / "install.py"}" --uninstall'}.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, text)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def add_to_linux():
    def quoted(path):  # .desktop files give these characters a meaning, twice over
        text = re.sub(r'(["`$\\])', r"\\\1", str(path)).replace("\\", "\\\\")
        return '"' + text.replace("%", "%%") + '"'

    SHORTCUT.parent.mkdir(parents=True, exist_ok=True)
    icon = str(TARGET / "assets/icon.png").replace("\\", "\\\\")
    SHORTCUT.write_text(f"""[Desktop Entry]
Type=Application
Name={NAME}
Comment=Encrypted chats and calls
Exec={quoted(PYTHON)} {quoted(TARGET / "main.py")}
Icon={icon}
Terminal=false
Categories=Network;InstantMessaging;
StartupWMClass=derek-chat
""", encoding="utf-8")


def install():
    if SOURCE == TARGET.resolve():
        raise Problem("This is the installed copy. To update it, run install.py from a newer one.")
    missing = [name for name in CODE if not (SOURCE / name).exists()]
    if missing:
        raise Problem(f"These are missing from this folder: {', '.join(missing)}")
    # It gets a private copy of AppData, so Windows couldn't find the installed app
    if WINDOWS and "WindowsApps" in sys.base_prefix:
        raise Problem("This doesn't work with Python from the Microsoft Store. Get it from python.org, then try again.")
    check_closed()
    version = re.search(r'^VERSION = "([^"]+)"', (SOURCE / "backend/state.py").read_text(encoding="utf-8"), re.M)[1]
    print(f"Installing {NAME} {version} in {TARGET}")
    TARGET.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("Downloading what it needs. This can take a few minutes.")
    install_packages()
    for name in CODE + [name for name in EXTRAS if (SOURCE / name).is_dir()]:
        copy(name)
    copied = copy_data()
    add_to_windows(version) if WINDOWS else add_to_linux()
    print(f"Done. Open {NAME} from your {'Start menu' if WINDOWS else 'app list'}.")
    if copied:
        print("Your accounts came along. Only use the installed app from now on, or the two copies will get out of step.")
    if not (TARGET / "assets").is_dir():
        print("There was no assets folder, so it has no icon, sounds or fonts. Add one next to install.py and run this again.")


def uninstall():
    check_closed()
    if not SHORTCUT.exists() and not TARGET.exists():
        raise Problem(f"{NAME} isn't installed.")
    data = TARGET / "data"
    erase = False
    if data.exists():
        print("Your chat keys are saved with the app. Without them, your messages can't be read again on this computer.")
        try:
            erase = input('Type "delete" to delete them too, or press Enter to keep them: ').strip().lower() == "delete"
        except EOFError:
            pass
    SHORTCUT.unlink(missing_ok=True)
    for name in [*CODE, *EXTRAS, PROGRAM_FOLDER, "icon.ico", "__pycache__", *(["data"] if erase else [])]:
        remove(TARGET / name)
    if WINDOWS:
        import winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        except FileNotFoundError:
            pass
    try:
        TARGET.rmdir()
    except OSError:
        pass  # your data is still there
    print(f"{NAME} was uninstalled." + (f" Your keys are still in {data}" if data.exists() else ""))


if __name__ == "__main__":
    failed = False
    try:
        if not WINDOWS and not sys.platform.startswith("linux"):
            raise Problem("This only works on Windows and Linux. On a Mac, run main.py.")
        uninstall() if "--uninstall" in sys.argv[1:] else install()
    except Problem as problem:
        failed = True
        print(problem)
    except OSError as error:
        failed = True
        print(f"Something went wrong: {error}")
    if WINDOWS:  # so the window doesn't close before you've read it
        try:
            input("Press Enter to close this.")
        except EOFError:
            pass
    sys.exit(failed)
