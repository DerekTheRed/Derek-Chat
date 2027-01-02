"""Everything about the server that you might want to change."""
import importlib.util
from pathlib import Path

# The biggest file people can send, in megabytes. Apps pick up a change within a few seconds of a restart
MAX_FILE_MB = 50
# The longest message people can send, in characters. Most emojis count as two or more
MAX_MESSAGE_LENGTH = 512
# The most space one person's files can take up, in megabytes
MAX_USER_MB = 2000
# How many days the server keeps photos and files before deleting them. 0 = forever
FILE_DAYS = 30
# The most people a group can have, counting invites. All of them can be in a call at once
MAX_GROUP_MEMBERS = 256
# The most data someone's shared screen or camera can use, in megabits per second. More looks better while a
# lot is moving, but the server sends this much to every viewer
STREAM_MEGABITS = 12
# The most pictures per second in a stream. Apps send fewer if their computer or connection can't keep up
STREAM_FPS = 60
# A device that hasn't been used for this many days has to log in again
UNUSED_DAYS = 90
# The longest notice, in characters. Anything after that is cut off
MAX_NOTICE_LENGTH = 5000

ROOT = Path(__file__).resolve().parent
# Whatever you write in this file is shown to everyone on the server, above their chats. It takes up to about
# 10 seconds to appear, without a restart. Empty or delete the file to take it down
NOTICE_FILE = ROOT / "notice.txt"
# Everything the server saves. Delete this file to start over
DATABASE = ROOT / "data" / "server.db"

# For notifications that arrive right away on Android. It's the private key of a service account from your own Firebase
# project. Without it, phones only check every 15 minutes or so while the app is closed. Never share this file
FIREBASE_FILE = ROOT / "firebase.json"

# Printed when the server starts, and shown in the app's server info. Raise it whenever you change the server
VERSION = "2.5.0"
# What the app and the server have to agree on. Raise both if the other one has to be updated too
PROTOCOL = 4
# Raise this, and the app's, if a change means that chats from before it can't be opened anymore
CHAT_VERSION = 1
# Raise this if the tables in database.py change in a way that older databases don't fit. New tables are added to them. The server won't start with a database from another version
DATABASE_VERSION = 2

# ---------- worked out from the ones above ----------

# The server can't read messages, so it can only check their encrypted size. Apps round that up to a power of 2, so
# it says less about what's in them. This leaves room for characters that take 6 bytes, and what encrypting adds
MAX_MESSAGE_BYTES = 2 ** max(8, (MAX_MESSAGE_LENGTH * 6 + 300).bit_length()) + 128
MAX_MESSAGE_TEXT = (MAX_MESSAGE_BYTES + 2) // 3 * 4
MAX_FILE_BYTES = int(MAX_FILE_MB * 1_048_576)
# Apps round the size up a little and encrypting adds some too, then base64 makes everything a third bigger
MAX_FILE_TEXT = (MAX_FILE_BYTES + MAX_FILE_BYTES // 8 + 1024 + 2) // 3 * 4
# Calls need one of these, which "pip install websockets" gives you
CAN_CALL = any(map(importlib.util.find_spec, ("websockets", "wsproto")))
