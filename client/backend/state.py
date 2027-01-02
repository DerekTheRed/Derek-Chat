"""What the app knows right now. Everything here is filled in by logging in and syncing, and forgotten when you log out."""
VERSION = "2.7.0"  # shown in client settings. Raise it whenever you change the app
# Filled in by login() and sync()
TOKEN = None
MY_ID = None
USERNAME = None
CHAT_IDS = {}
MEMBERS = {}
STATUS = {}  # chat name -> "ready", "invite" (to you), "waiting", "nokey" or "old" (see CHAT_VERSION)
KEYS = {}    # chat ID -> AES key
ACTIVITY = {}  # chat name -> (last message time or None, chat creation time), in UTC
AVATARS = {}  # user ID -> (version, PNG bytes)
UNREAD = {}  # chat name -> how many of their messages you haven't seen
GROUPS = {}  # chat name -> {"owner", "state", "people", ...}, only for group chats
RINGS = {}  # chat ID -> {epoch: AES key}, only for group chats. Their entry in KEYS is your own secret
LOGS = {}  # chat ID -> group_history.History, only for group chats
HIDDEN = {}  # chat ID -> how many messages this device has seen that the server doesn't send anymore
MESSAGE_IDS = {}  # chat ID -> {message ID: (the ID inside it, how many times it was edited)}
SERVER_VERSION = None
NAMES = {}  # user ID -> username, for people in your groups
ACCOUNT_KEY = None  # encrypts copies of your chat keys, which the server keeps for your other devices
# "ready", "locked" if the account has a key but this device doesn't, "missing" if it doesn't have one, or None
# if you aren't logged in
VAULT_STATE = None
NEW_ACCOUNT = False  # True right after signing up, which is the only time a key is made by itself
VAULT = {}  # what's known about those copies: "id" and "version" as in /me, and the "keys" they cover
VAULT_OFF = set()  # IDs of chats whose keys you told the server not to keep
VAULT_TRIED = set()  # (chat ID, key) pairs that came from there, so a bad one is only tried once
GROUP_PICTURES = {}  # chat ID -> (version, PNG bytes)
GROUP_NUMBERS = {}  # chat ID -> (what the group looked like, its safety number)
# chat name -> {"id", "caller", "ticket", "people" in it, "ringing" for you}, for calls happening now
CALLS = {}
CAN_CALL = False  # whether the server supports them
CAN_PUSH = False  # whether the server can wake up phones
CAN_WATCH = False  # whether the server can tell us right away when something changes
NOTICE = None  # what the server's host wants everyone to know: "id", "text" and "updated_at". None if there isn't one
BLOCKED = {}  # user ID -> username, for everyone you've blocked
CHANGES = {}  # chat name -> how many edits, deletes and reactions it has had
COUNTS = {}  # chat name -> how many messages it has, or None if the server didn't say
LOADED = {}  # chat ID -> what get_messages() found last, see messages.py
MAX_FILE_BYTES = 50 * 1_048_576  # the server says what these really are
MAX_MESSAGE_LENGTH = 2000
FILE_DAYS = 0  # how long the server keeps files, or 0 for forever
LIMITS = {}  # the server's other settings, like "stream_fps"
PRIVACY = {"read_receipts": True, "show_online": True, "allow_invites": True}  # your settings, kept on the server
LAST_ACTIVE = {}  # chat name -> when their app last checked in (UTC), or None
TYPING = {}  # (chat ID, user ID) -> when they stop being shown as typing, see typists.py
AWAY = False  # True while the window is closed to the tray, so you don't show as online
KEYS_CHECKED = False  # whether keys for deleted chats have been cleared out
CLIENT = {"notifications": True, "message_text": True, "sound": True, "background": True,
          "hide_address": False,
          "media_volume": 100,  # for videos and audio
          # For calls: device IDs or "" for the system's default, then volumes in percent
          "mic": "", "speaker": "", "camera": "", "mic_volume": 100, "volumes": {},
          "share_sound": True,
          "notice_seen": "",  # ID of the last server notice you opened
          "kept_off": []}  # chats whose keys you told the server not to keep. Here too, so it can't forget
READ_SENT = {}  # chat ID -> (message count, reaction number) already reported as read
# The last server used, and its ID
SERVER = SERVER_ID = None
