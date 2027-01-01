"""What kind a file is, going by its name and what's in it."""
from backend.storage import extension

PHOTOS = ("png", "jpg", "jpeg", "webp", "bmp")  # shown in the chat. Anything else is sent as a file
# What the built in player handles
VIDEO = {"mp4", "mov", "m4v", "webm", "mkv", "avi"}
AUDIO = {"mp3", "m4a", "aac", "wav", "ogg", "opus", "flac"}
# Files that open as text. Anything ending in something else is saved instead
TEXT = set("""txt text md markdown rst log csv tsv json jsonl json5 xml svg html htm xhtml css scss sass less yaml yml toml
    ini cfg conf properties env editorconfig gitignore gitattributes dockerignore desktop service diff patch tex bib srt vtt
    py pyw pyi ipynb js mjs cjs jsx ts tsx vue svelte c h cc cpp cxx hh hpp hxx ino cs java kt kts scala groovy gradle go rs swift
    m mm rb php pl pm lua luau r jl dart zig nim v sv vhd vhdl hs ml mli fs fsx clj cljs lisp el scm erl hrl ex exs asm s
    sh bash zsh fish ps1 psm1 bat cmd sql graphql gql proto cmake mk make dockerfile tf hcl nix vim glsl hlsl frag vert shader
    wgsl cu cuh gd pas f f90 f95 cob ada d sol vb vbs awk sed qss qml""".split())
CODE_NAMES = {"makefile", "dockerfile", "gemfile", "rakefile", "procfile", "jenkinsfile", "vagrantfile"}
TEXT_NAMES = {"readme", "license", "licence", "copying", "changelog", "authors", "todo", "notes"} | CODE_NAMES
PROSE = {"txt", "text", "md", "markdown", "rst", "log", "srt", "vtt", ""}  # these wrap, and don't get line numbers
MAX_TEXT_BYTES = 2 * 1_048_576  # bigger files are saved instead, because showing them would be slow


def file_size(count):
    for unit in ("bytes", "KB", "MB"):
        if count < 1024 or unit == "MB":
            return f"{count:.0f} {unit}" if unit == "bytes" or count >= 10 else f"{count:.1f} {unit}"
        count /= 1024


def is_media(data, ending):
    """Whether a file really is the kind of video or sound that its name says. Otherwise something very different
    could be handed to the player, like a playlist that connects to other places."""
    if ending in ("mp4", "mov", "m4v", "m4a"):
        return data[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")
    if ending in ("webm", "mkv"):
        return data.startswith(b"\x1aE\xdf\xa3")
    if ending in ("avi", "wav"):
        return data[:4] in (b"RIFF", b"RF64") and data[8:12] == (b"AVI " if ending == "avi" else b"WAVE")
    if ending in ("ogg", "opus", "flac"):
        return data.startswith(b"fLaC" if ending == "flac" else b"OggS")
    return ending in ("mp3", "aac") and (data.startswith(b"ID3") or len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)


def file_kind(file):
    """What the viewer would open a file as: "video", "audio" or "text". None if it can only be saved."""
    ending = extension(file["name"])
    if ending in VIDEO | AUDIO:
        return "video" if ending in VIDEO else "audio"
    whole = file["name"].lower()  # like "env", because dots at the start are removed
    if ((ending or whole) in TEXT or whole in TEXT_NAMES) and file["size"] <= MAX_TEXT_BYTES:
        return "text"
    return None


def decode_text(data):
    """A file's text, or None if it isn't really text."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", "replace")
    elif b"\0" in data[:8192]:
        return None
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")  # from older Windows programs
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2029", "\n").replace("\0", "\ufffd")
