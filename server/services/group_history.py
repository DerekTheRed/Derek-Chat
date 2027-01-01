"""A group's history: who was let in, who left, and which keys it has used. Every entry is signed by the person
who made it and includes the fingerprint of the one before it, so the server can keep the history and pass it on,
but can't add anyone, bring anyone back or change a key. The app has
this in backend/ and the server in services/, and both have to be the same."""
import base64
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

START = b"derek-chat group history:"  # so these signatures can't be used for anything else
BOX_KEY = 1184  # bytes in an ML-KEM-768 public key. Someone's whole public key is that, then the one they sign with
PUBLIC_KEY = BOX_KEY + 32
MAX_ENTRY = 1000  # bytes


def signing_key(secret):
    """Made from a member's own secret for the group, so all of their devices have the same one."""
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"group-signing:" + secret).digest())


def fingerprints(public_key):
    """What the history says about someone's public key."""
    if len(public_key) != PUBLIC_KEY:
        raise ValueError("Bad public key")
    return {"key": public_key[BOX_KEY:].hex(), "box": hashlib.sha256(public_key[:BOX_KEY]).hexdigest()}


def commitment(key):
    """Says which key an epoch has, without giving it away."""
    return hashlib.sha256(b"group-epoch:" + key).hexdigest()


def _is_id(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value) is not None


def _is_hex(value):
    return isinstance(value, str) and len(value) == 64 and not set(value) - set("0123456789abcdef")


class History:
    def __init__(self, chat_id):
        self.chat_id = chat_id
        self.heads = []  # the fingerprint of every entry
        self.owner = None
        self.members = {}  # user ID -> their fingerprints(), in the order they joined
        self.invited = set()  # user IDs the owner has invited, who aren't in yet
        self.epochs = []  # a commitment() for each
        self.stale = True  # True if someone left since the newest key was made, so it can't be used
        self.keys = []  # (user ID, key they signed with, first epoch, last epoch or None), including people who left

    def write(self, me, secret, kind, **details):
        """Signs the entry that would come next. It isn't added."""
        entry = json.dumps({"chat": self.chat_id, "number": len(self.heads), "before": self.heads[-1] if self.heads else "",
                            "by": me, "kind": kind, **details}, separators=(",", ":")).encode()
        return base64.b64encode(signing_key(secret).sign(START + entry) + entry).decode()

    def add(self, text):
        """Checks an entry and takes it in. Raises ValueError if it isn't allowed, and then nothing changes."""
        data = base64.b64decode(text, validate=True)
        if not 64 < len(data) <= MAX_ENTRY:
            raise ValueError("Bad entry")
        signature, raw = data[:64], data[64:]
        try:
            entry = json.loads(raw)
        except RecursionError:
            raise ValueError("Bad entry")
        if not isinstance(entry, dict):
            raise ValueError("Bad entry")
        by, kind, who = entry.get("by"), entry.get("kind"), entry.get("who")
        if (entry.get("chat") != self.chat_id or entry.get("number") != len(self.heads) or not _is_id(by)
                or entry.get("before") != (self.heads[-1] if self.heads else "")):
            raise ValueError("That entry doesn't come next")
        signer = self.members.get(by)
        if kind == "create":
            if self.heads or not (_is_hex(entry.get("key")) and _is_hex(entry.get("box"))):
                raise ValueError("Bad start")
            signer = entry
        if signer is None:
            raise ValueError("Signed by someone who isn't in the group")
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(signer["key"])).verify(signature, START + raw)
        except InvalidSignature:
            raise ValueError("Bad signature")

        if kind == "create":
            self.owner = by
            self._let_in(by, entry)
        elif kind == "invite":
            if by != self.owner or not _is_id(who) or who in self.members:
                raise ValueError("Only the owner can invite people")
            self.invited.add(who)
        elif kind == "add":
            if who not in self.invited or not (_is_hex(entry.get("key")) and _is_hex(entry.get("box"))):
                raise ValueError("The owner didn't invite them")
            self.invited.remove(who)
            self._let_in(who, entry)
        elif kind == "remove":
            if by not in (self.owner, who):
                raise ValueError("Only the owner can remove people")
            if who in self.invited:
                self.invited.remove(who)
            elif who in self.members:
                self._take_out(who)
            else:
                raise ValueError("They aren't in the group")
        elif kind == "claim":  # the owner's account is gone. The server checks that it's really their turn
            if by == self.owner:
                raise ValueError("They're already the owner")
            self._take_out(self.owner)
            self.owner = by
        elif kind == "epoch":
            if entry.get("epoch") != len(self.epochs) + 1 or not _is_hex(entry.get("commitment")):
                raise ValueError("Bad key")
            self.epochs.append(entry["commitment"])
            self.stale = False
        else:
            raise ValueError("Unknown kind of entry")
        self.heads.append(hashlib.sha256(data).hexdigest())
        return entry

    def _let_in(self, who, entry):
        self.members[who] = {"key": entry["key"], "box": entry["box"]}
        self.keys.append((who, entry["key"], max(len(self.epochs), 1), None))

    def _take_out(self, who):
        del self.members[who]
        self.stale = True
        self.keys = [(person, key, first, len(self.epochs) if person == who and last is None else last)
                     for person, key, first, last in self.keys]
        if who == self.owner:
            self.owner = next(iter(self.members), None)

    def signed(self, who, epoch, data, signature):
        """True if who signed this, with a key they had in the group during that epoch."""
        for person, key, first, last in self.keys:
            if person == who and first <= epoch and (last is None or epoch <= last):
                try:
                    Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(signature, data)
                    return True
                except InvalidSignature:
                    pass
        return False

    def summary(self):
        """For the safety number: how the group started, everyone in it, and every key it has had."""
        people = ",".join(f"{who}:{keys['key']}:{keys['box']}" for who, keys in sorted(self.members.items()))
        return f"{self.chat_id}|{self.heads[0]}|{self.owner}|{people}|{','.join(self.epochs)}".encode()


def replay(chat_id, entries):
    """The history from all of its entries."""
    history = History(chat_id)
    for entry in entries:
        history.add(entry)
    return history
