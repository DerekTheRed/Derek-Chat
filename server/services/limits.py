"""Stops anyone from trying passwords all day, filling the disk, or sending more than the server can handle."""
import asyncio
import threading
from collections import deque
from time import monotonic

MAX_BODY = 1_000_000  # bytes in an ordinary request. Files have a limit of their own

_lock = threading.Lock()
_seen = {}  # (what, who) -> when it happened lately


def allow(what, who, most, seconds):
    """False if who has done this too often. Otherwise it counts as doing it once more."""
    now = monotonic()
    with _lock:
        if len(_seen) > 50_000:  # forget everyone who has been quiet for a while
            for key in [key for key, times in _seen.items() if now - times[-1] > 3600]:
                del _seen[key]
        times = _seen.setdefault((what, who), deque(maxlen=most))
        if len(times) == most and now - times[0] < seconds:
            return False
        times.append(now)
        return True


def forgive(what, who):
    """After getting it right, earlier mistakes don't count."""
    with _lock:
        _seen.pop((what, who), None)


def address(scope):
    """Where a request came from. Through a Cloudflare tunnel they all seem to come from this computer, and
    only then is Cloudflare's word for it used. Otherwise anyone could make one up."""
    found = (scope.get("client") or ("unknown",))[0]
    if found in ("127.0.0.1", "::1"):
        headers = dict(scope.get("headers") or ())
        return headers.get(b"cf-connecting-ip", found.encode()).decode("latin-1")[:64]
    return found


class TooMany(Exception):
    """Someone is doing something too often."""


def limit(what, who, most, seconds):
    if not allow(what, who, most, seconds):
        raise TooMany


class BodyLimit:
    """Refuses big requests before they're read into memory. Only people who are logged in can send files."""

    def __init__(self, app, max_file, logged_in):
        self.app, self.max_file, self.logged_in = app, max_file, logged_in

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers, limit = dict(scope["headers"]), MAX_BODY
        if scope["method"] == "POST" and scope["path"].startswith("/chats/") and scope["path"].endswith("/images"):
            token = headers.get(b"authorization", b"").decode("latin-1").removeprefix("Bearer ")
            if await asyncio.to_thread(self.logged_in, token) is not None:
                limit = self.max_file
        size = headers.get(b"content-length", b"0")
        if not size.isdigit() or int(size) > limit:
            await self.refuse(send)
            return
        got = 0

        async def counted():
            nonlocal got
            message = await receive()
            got += len(message.get("body", b""))
            if got > limit:  # it didn't say how big it was
                return {"type": "http.disconnect"}
            return message

        await self.app(scope, counted, send)

    async def refuse(self, send):
        body = b'{"detail":"That is too large for this server"}'
        await send({"type": "http.response.start", "status": 413, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})
