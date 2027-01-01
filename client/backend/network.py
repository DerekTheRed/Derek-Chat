"""Talking to the server."""
import http.client
import io
import json
import re
import select
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, getproxies, HTTPRedirectHandler, Request

from . import state, storage

PROTOCOL = 4  # the server has to have the same one, see its config.py
MAX_ANSWER = 200_000_000  # bytes. Anything bigger than that isn't a real answer


class _Upload(io.BytesIO):
    """Reports how much has been sent. It also makes the timeout apply to each piece,
    so a big file on a slow connection isn't cut off."""

    def __init__(self, data, progress):
        super().__init__(data)
        self.size, self.progress = len(data), progress

    def read(self, count=-1):
        piece = super().read(count)
        self.progress(self.tell() / self.size)
        return piece


_connections = threading.local()  # each thread has its own


def _open_connection(timeout):
    """A connection to the server, and whether it was already open. Connecting takes several trips to the
    server and back, so it's kept for next time."""
    old = getattr(_connections, "current", None)
    if old:
        address, connection = old
        # If there's something to read before we've asked anything, the server is hanging up
        if address == state.SERVER and connection.sock and not select.select([connection.sock], [], [], 0)[0]:
            connection.sock.settimeout(timeout)
            return connection, True
        connection.close()
    parts = urlsplit(state.SERVER)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise OSError("That isn't an address")
    kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = kind(parts.hostname, parts.port, timeout=timeout)
    _connections.current = state.SERVER, connection
    return connection, False


class _SameServer(HTTPRedirectHandler):
    """Only follows the server to another address on itself, or from HTTP to HTTPS. Your token goes along, so it
    can't be sent anywhere else."""

    def redirect_request(self, request, file, code, message, headers, url):
        old, new = urlsplit(request.full_url), urlsplit(url)
        safer = old.scheme == "http" and new.scheme == "https"
        if old.hostname != new.hostname or not (safer or (old.scheme, old.port) == (new.scheme, new.port)):
            raise OSError("The server tried to send you somewhere else")
        return super().redirect_request(request, file, code, message, headers, url)


_open_url = build_opener(_SameServer).open


def _read_all(response, timeout):
    """The whole answer, if it isn't endless or sent so slowly that it might as well be."""
    parts, size, end = [], 0, time.monotonic() + (30 if timeout < 60 else 3600)
    while piece := response.read1(262_144):
        parts.append(piece)
        size += len(piece)
        if size > MAX_ANSWER or time.monotonic() > end:
            raise OSError("The server's answer was too big or too slow")
    return b"".join(parts)


def _request(path, data, headers, method, timeout):
    """Returns the answer's bytes. Raises HTTPError or OSError, like urlopen does."""
    while True:
        connection, reused = _open_connection(timeout)
        try:
            connection.request(method, urlsplit(state.SERVER).path + path, body=data, headers=headers)
            response = connection.getresponse()
            answer = _read_all(response, timeout)
        except (OSError, http.client.HTTPException) as error:
            connection.close()
            _connections.current = None
            # It can close just as we use it. Only asking for something is safe to repeat
            if reused and method == "GET" and not isinstance(error, TimeoutError):
                continue
            raise error if isinstance(error, OSError) else OSError("The connection broke")
        if response.will_close:
            _connections.current = None
        if response.status >= 300:
            raise HTTPError(state.SERVER + path, response.status, response.reason, response.headers, io.BytesIO(answer))
        return answer


def api(path, body=None, method=None, timeout=5, progress=None):
    headers = {"Content-Type": "application/json", "X-Chat-Protocol": str(PROTOCOL)}
    if state.TOKEN:
        headers["Authorization"] = f"Bearer {state.TOKEN}"
    data = json.dumps(body).encode() if body is not None else None
    if progress:
        headers["Content-Length"] = str(len(data))
        data = _Upload(data, progress)
    method = method or ("GET" if data is None else "POST")
    if progress or getproxies():  # big files get a connection of their own
        with _open_url(Request(state.SERVER + path, data=data, headers=headers, method=method), timeout=timeout) as response:
            answer = _read_all(response, timeout)
    else:
        try:
            answer = _request(path, data, headers, method, timeout)
        except HTTPError as error:
            if error.code not in (301, 302, 307, 308) or method != "GET":
                raise
            with _open_url(Request(state.SERVER + path, headers=headers), timeout=timeout) as response:  # which follows it
                answer = _read_all(response, timeout)
    try:
        return storage.parse_json(answer)
    except ValueError:
        raise OSError("That address isn't a chat server")


def error_text(error):
    """The server's explanation, or a general message."""
    if not isinstance(error, HTTPError):
        return "Couldn't connect to the server"
    try:
        detail = storage.parse_json(error.read(100_000))["detail"]
    except (OSError, ValueError, KeyError, TypeError):
        detail = None
    return detail[:300] if isinstance(detail, str) else f"Server error ({error.code})"


_warned = set()  # what you were warned about. Doing it again means you're sure


def _sure(question):
    """False the first time something is asked, and True after that."""
    sure = question in _warned
    _warned.add(question)
    return sure


class _WrongVersion(OSError):
    """It's a chat server, but this app can't use it. The text says which one to update."""


def find_server():
    """Its ID. Raises OSError if it isn't a chat server that this app can use."""
    answer = api("/")
    server_id = answer.get("server_id") if isinstance(answer, dict) else None
    if not isinstance(server_id, str) or not re.fullmatch("[0-9a-f]{32}", server_id):
        raise OSError("That address isn't a chat server")
    if answer.get("protocol") != PROTOCOL:
        theirs = answer.get("protocol")
        older = type(theirs) is not int or theirs < PROTOCOL
        raise _WrongVersion("That server is out of date. Update it to use this app." if older else
                            "This app is out of date. Update it to use that server.")
    return server_id


def _load_server():
    """Starts with the one that was used last, if there is one."""
    state.SERVER, state.SERVER_ID = storage.saved_text("server") or "", storage.saved_text("server_id")


_load_server()


def set_server(address):
    """Points the app at a server. Returns None, or a message to show."""
    address = address.strip().rstrip("/")
    if "://" not in address:
        address = "https://" + address  # plain http only if typed
    try:
        parts = urlsplit(address)
        host = parts.hostname
    except ValueError:
        host = None
    if not host or parts.scheme not in ("http", "https"):
        return "That isn't a server address"
    address = f"{parts.scheme}://{address.partition('://')[2]}"
    if parts.scheme == "http" and host not in ("localhost", "127.0.0.1", "::1") and not _sure(("http", address)):
        return "This connection isn't encrypted. Try again to use it anyway."
    previous, state.SERVER, state.TOKEN = state.SERVER, address, None  # a token is only ever for the server that made it
    try:
        server_id = find_server()
    except (OSError, ValueError) as error:
        state.SERVER = previous
        if isinstance(error, _WrongVersion):
            return str(error)
        if address.startswith("https://"):
            return "Couldn't connect to that server. If it doesn't use HTTPS, add http:// to the start of the address."
        return "Couldn't connect to that server"
    # Anyone can copy a server's ID, and would then get messages encrypted with the keys you have for the real one
    known = storage.saved_text(f"{server_id}:address")
    if known is not None and known != address and not _sure(("moved", address, server_id)):
        state.SERVER = previous
        return "This server has a new address. Only try again if you know that it moved."
    state.SERVER_ID = server_id
    storage.save_keys({"server": state.SERVER.encode(), "server_id": state.SERVER_ID.encode(), f"{server_id}:address": state.SERVER.encode(),
                "token": None})
    return None
