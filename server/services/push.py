"""Wakes up phones when there's something new, through Google's Firebase, like other Android apps do. It only works with
your own Firebase project, whose private key goes in the file that config.py says. All that Google gets is which phone to
wake. The phone then asks this server what's new, and nothing about that goes through Google."""
import base64
import json
import threading
import time
from functools import lru_cache
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from config import FIREBASE_FILE
from models.pushes import forget_push_token, get_push_tokens

WAIT = 0.3  # seconds, so several messages at once only wake a phone once
SEND = "https://fcm.googleapis.com/v1/projects/{}/messages:send"

_people, _lock, _something = set(), threading.Lock(), threading.Event()
_thread = None
_access = None, 0  # Google's token for sending, and when it ends


@lru_cache(maxsize=1)
def _account():
    """What's in the Firebase file, or None."""
    try:
        account = json.loads(FIREBASE_FILE.read_text(encoding="utf-8"))
        load_pem_private_key(account["private_key"].encode(), None)
        return {name: account[name] for name in ("project_id", "client_email", "private_key", "token_uri")}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"{FIREBASE_FILE.name} can't be used, so phones only check for messages now and then: {error!r}")
        return None


def available():
    return _account() is not None


def notify(user_ids):
    """Wakes these people's phones soon. Can be used from any thread."""
    global _thread
    if not user_ids or not available():
        return
    with _lock:
        _people.update(user_ids)
        if _thread is None:
            _thread = threading.Thread(target=_work, daemon=True)
            _thread.start()
    _something.set()


def _work():
    while True:
        _something.wait()
        time.sleep(WAIT)
        _something.clear()
        with _lock:
            people = set(_people)
            _people.clear()
        try:
            for token in get_push_tokens(people):
                _send(token)
        except Exception as error:  # a problem with Google shouldn't stop the next ones
            print(f"Couldn't wake phones: {error!r}")


def _part(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def _sign_in():
    """Google's token for sending, which lasts an hour."""
    global _access
    token, end = _access
    if time.time() < end - 60:
        return token
    account, now = _account(), int(time.time())
    claim = b".".join(_part(json.dumps(part).encode()) for part in ({"alg": "RS256", "typ": "JWT"}, {
        "iss": account["client_email"], "scope": "https://www.googleapis.com/auth/firebase.messaging",
        "aud": account["token_uri"], "iat": now, "exp": now + 3600}))
    signature = load_pem_private_key(account["private_key"].encode(), None).sign(claim, PKCS1v15(), SHA256())
    body = urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": (claim + b"." + _part(signature)).decode()})
    with urlopen(Request(account["token_uri"], body.encode()), timeout=10) as answer:
        found = json.load(answer)
    _access = found["access_token"], now + found["expires_in"]
    return _access[0]


def _send(token):
    message = {"message": {"token": token, "data": {"check": "1"}, "android": {
        "priority": "HIGH", "collapse_key": "check", "ttl": "86400s"}}}  # only the newest one waits if the phone is off
    request = Request(SEND.format(_account()["project_id"]), json.dumps(message).encode(),
                      {"Authorization": f"Bearer {_sign_in()}", "Content-Type": "application/json"})
    try:
        urlopen(request, timeout=10).close()
    except HTTPError as error:
        if error.code == 404:  # the app was removed from that phone
            forget_push_token(token)
        else:
            print(f"Google refused to wake a phone ({error.code}): {error.read(300)!r}")
