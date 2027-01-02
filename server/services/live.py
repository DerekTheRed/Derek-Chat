"""Tells apps right away when something changed, so they don't have to keep asking. It only says that
they should look, never what changed. Who's typing goes through here too, and isn't kept anywhere."""
import asyncio
import json
from time import monotonic

CHECK_SECONDS = 60  # how often to check that someone is still logged in
MAX_APPS = 20  # connected at once for each person
WATCHING = {}  # user ID -> an _App for each one they have connected
_loop = None


class _App:
    """What one connected app hasn't been told yet."""

    def __init__(self):
        self.news = asyncio.Event()
        self.changed = False
        self.typing = {}  # (chat ID, user ID) -> whether they are


def start():
    """Has to run in the server's own loop, before anything else here."""
    global _loop
    _loop = asyncio.get_running_loop()


def tell(user_ids):
    """Can be used from any thread."""
    if _loop is not None and not _loop.is_closed() and user_ids:
        _loop.call_soon_threadsafe(_wake, set(user_ids))


def _wake(user_ids):
    for user_id in user_ids:
        for app in WATCHING.get(user_id, ()):
            app.changed = True
            app.news.set()


def tell_typing(user_ids, chat_id, person, on):
    """Can be used from any thread too."""
    if _loop is not None and not _loop.is_closed() and user_ids:
        _loop.call_soon_threadsafe(_wake_typing, set(user_ids), (chat_id, person), on)


def _wake_typing(user_ids, who, on):
    for user_id in user_ids:
        for app in WATCHING.get(user_id, ()):
            app.typing[who] = on
            app.news.set()


async def watch(socket, user_id, logged_in, heard):
    """Keeps one app up to date until it disconnects. logged_in() says if it still may be, and heard(text) gets
    what it says."""
    if len(WATCHING.get(user_id, ())) >= MAX_APPS:
        await socket.close()
        return
    app = _App()
    WATCHING.setdefault(user_id, []).append(app)
    reading = asyncio.create_task(_until_gone(socket, heard))
    checked = monotonic()
    try:
        while not reading.done():
            waiting = asyncio.create_task(app.news.wait())
            await asyncio.wait((waiting, reading), timeout=CHECK_SECONDS, return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
            if monotonic() - checked >= CHECK_SECONDS:
                checked = monotonic()
                if not await asyncio.to_thread(logged_in):
                    break
            if app.news.is_set() and not reading.done():
                app.news.clear()
                typing, app.typing, changed, app.changed = app.typing, {}, app.changed, False
                for (chat_id, person), on in typing.items():
                    await asyncio.wait_for(socket.send_text(json.dumps({"chat": chat_id, "user": person, "typing": on})), 10)
                if changed:
                    await asyncio.wait_for(socket.send_text("changed"), 10)
                await asyncio.sleep(0.05)  # many changes at once are only worth one look
    except Exception:
        pass  # they disconnected, or are too slow to keep up. Their app connects again
    finally:
        reading.cancel()
        WATCHING[user_id].remove(app)
        if not WATCHING[user_id]:
            del WATCHING[user_id]
        try:
            await asyncio.wait_for(socket.close(), 3)
        except Exception:
            pass  # already gone


async def _until_gone(socket, heard):
    while (message := await socket.receive())["type"] != "websocket.disconnect":
        text = message.get("text")
        if text and len(text) <= 200:  # anything longer isn't from the app
            await asyncio.to_thread(heard, text)
