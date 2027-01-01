"""Tells apps right away when something changed, so they don't have to keep asking. It only says that
they should look, never what changed."""
import asyncio
from time import monotonic

CHECK_SECONDS = 60  # how often to check that someone is still logged in
MAX_APPS = 20  # connected at once for each person
WATCHING = {}  # user ID -> an event for each of their connected apps
_loop = None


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
        for event in WATCHING.get(user_id, ()):
            event.set()


async def watch(socket, user_id, logged_in):
    """Keeps one app up to date until it disconnects. logged_in() says if it still may be."""
    if len(WATCHING.get(user_id, ())) >= MAX_APPS:
        await socket.close()
        return
    event = asyncio.Event()
    WATCHING.setdefault(user_id, []).append(event)
    reading = asyncio.create_task(_until_gone(socket))
    checked = monotonic()
    try:
        while not reading.done():
            waiting = asyncio.create_task(event.wait())
            await asyncio.wait((waiting, reading), timeout=CHECK_SECONDS, return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
            if monotonic() - checked >= CHECK_SECONDS:
                checked = monotonic()
                if not await asyncio.to_thread(logged_in):
                    break
            if event.is_set() and not reading.done():
                event.clear()
                await asyncio.wait_for(socket.send_text("changed"), 10)
                await asyncio.sleep(0.05)  # many changes at once are only worth one look
    except Exception:
        pass  # they disconnected, or are too slow to keep up. Their app connects again
    finally:
        reading.cancel()
        WATCHING[user_id].remove(event)
        if not WATCHING[user_id]:
            del WATCHING[user_id]
        try:
            await asyncio.wait_for(socket.close(), 3)
        except Exception:
            pass  # already gone


async def _until_gone(socket):
    while (await socket.receive())["type"] != "websocket.disconnect":
        pass