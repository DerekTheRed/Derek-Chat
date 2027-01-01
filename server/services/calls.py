"""Voice calls. The server passes encrypted sound between the people in a call, and can't listen to it.
Calls only exist in memory, and nothing about them is saved or logged."""
import asyncio
import json
import uuid
from time import monotonic

RING_SECONDS = 30  # how long it rings for people. If nobody has answered by then, it hangs up
JOIN_SECONDS = 15  # how long the first person's app has to connect after starting a call
CHECK_SECONDS = 10  # how often to check that everyone is still logged in and in the chat
PING_SECONDS = 3  # so apps can tell a quiet call from a broken connection
MAX_FRAME = 1000  # bytes in one piece of sound, which is normally 345
PIECES_PER_SECOND = 40  # from one person. Normally it's 25, and a few more when someone starts sharing
MAX_WAITING = 25  # bundles kept for someone with a slow connection, about a second
MAX_SPEAKERS = 8  # how many people can be heard at once. More would only be noise, and a lot of traffic

MAX_SHARES = 4  # people sharing their screen at once
MAX_PICTURE = 4_000_000  # bytes in one update of a shared screen
MAX_SHARE_BYTES = 8_000_000  # the most each second from one shared screen
MAX_PICTURES_WAITING = 2_000_000  # bytes kept for a viewer with a slow connection

CALLS = {}  # call ID -> Call


class Side:
    """One person's connection. Sending goes through a queue, so a slow connection drops sound
    instead of holding up everyone else."""

    def __init__(self, socket, token, session, opus):
        self.socket = socket
        self.token = token
        self.opus = opus  # whether their app has it. A call only uses it if everyone does
        self.session = session  # random, so nobody's sound is ever encrypted with the same key twice
        self.queue = asyncio.Queue()
        self.writer = asyncio.create_task(self.write())

    def send(self, data):
        if isinstance(data, bytes) and self.queue.qsize() >= MAX_WAITING:
            return
        self.queue.put_nowait(data)

    async def write(self):
        try:
            while True:
                data = await self.queue.get()
                if isinstance(data, bytes):
                    await self.socket.send_bytes(data)
                else:
                    await self.socket.send_text(json.dumps(data))
        except Exception:
            pass  # they disconnected, which the reading side notices

    async def close(self, reason):
        self.writer.cancel()
        try:
            await asyncio.wait_for(self.socket.send_text(json.dumps({"type": "ended", "reason": reason})), 3)
            await asyncio.wait_for(self.socket.close(), 3)
        except Exception:
            pass  # already gone


class Call:
    def __init__(self, call_id, chat_id, starter, other, ticket, changed):
        self.id = call_id
        self.chat_id = chat_id
        self.starter = starter
        self.other = other  # who's being called, or None in a group
        self.ticket = ticket  # proves to everyone's apps that someone in the chat started it
        self.changed = changed
        self.answered = False
        self.started = monotonic()
        self.sides = {}  # user ID -> Side
        self.declined = set()  # user IDs it shouldn't ring for anymore
        self.speaking = {}  # user ID -> when they last sent sound
        self.pending = {}  # user ID -> their sound since the last bundle
        self.people_changed = False
        self.people_sent = 0
        self.shares = {}  # user ID -> Share, for people sharing their screen
        self.wake = asyncio.Event()

    def people_change(self):
        self.people_changed = True
        self.wake.set()

    def hear(self, user_id, data):
        now = monotonic()
        if user_id not in self.speaking:
            self.speaking = {who: when for who, when in self.speaking.items() if now - when < 0.5}
            if len(self.speaking) >= MAX_SPEAKERS:
                return
        self.speaking[user_id] = now
        waiting = self.pending.setdefault(user_id, [])
        if len(waiting) < 4:
            waiting.append(data)
        self.wake.set()


def call_entry(chat_id, user_id):
    """What /me says about a chat's call, or None."""
    for call in list(CALLS.values()):  # copied, because this runs in another thread
        if call.chat_id == chat_id:
            people = list(call.sides)
            ringing = (user_id != call.starter and user_id not in people and user_id not in call.declined
                       and monotonic() - call.started < RING_SECONDS)
            return {"id": call.id, "caller": call.starter, "ticket": call.ticket, "people": people, "ringing": ringing}
    return None


def _busy(user_id):
    return any(user_id in call.sides or user_id == call.starter and not call.sides for call in CALLS.values())


def start_call(call_id, chat_id, starter, other, ticket, allowed, changed):
    """other is who's being called, or None in a group. allowed(token, user ID, chat ID) says if someone
    can still be in the call. changed(chat ID) tells everyone in the chat to look again. Returns None, or why it can't start. Only call this from async code."""
    if any(call.chat_id == chat_id for call in CALLS.values()):
        return "There's already a call in this chat"
    if _busy(starter):
        return "You're already in a call"
    if other is not None and _busy(other):
        return "They're in another call"
    if call_id in CALLS:
        return "Try calling again"
    CALLS[call_id] = call = Call(call_id, chat_id, starter, other, ticket, changed)
    call.tasks = [asyncio.create_task(watch(call, allowed)), asyncio.create_task(deliver(call)),
                  asyncio.create_task(asyncio.to_thread(changed, chat_id))]
    return None


async def watch(call, allowed):
    """Ends calls that nobody answers, and takes out people who shouldn't be in them anymore."""
    checked = pinged = monotonic()
    while call.id in CALLS:
        await asyncio.sleep(1)
        now = monotonic()
        if not call.answered and now - call.started > RING_SECONDS:
            await finish(call, "no answer")
        elif not call.sides and now - call.started > JOIN_SECONDS:
            await finish(call, "hung up")
        elif now - checked > CHECK_SECONDS:
            checked = now
            for user_id, side in list(call.sides.items()):
                if not await asyncio.to_thread(allowed, side.token, user_id, call.chat_id):
                    await side.close("hung up")
                    await leave(call, user_id, side, "dropped")
        if now - pinged > PING_SECONDS:
            pinged = now
            for side in call.sides.values():
                side.send({"type": "ping"})


async def deliver(call):
    """Sends everyone what the others said, in one bundle at a time. One message for each piece of sound
    would be far too many in a big call. Each piece has its sender's ID and its length in front."""
    while call.id in CALLS:
        await call.wake.wait()
        await asyncio.sleep(0.01)  # so sound that arrives together leaves together
        call.wake.clear()
        now = monotonic()
        if call.people_changed:
            if now - call.people_sent > 0.2:  # when many people join at once, this goes out once for all of them
                call.people_changed, call.people_sent = False, now
                people = [{"id": user_id, "session": side.session, "opus": side.opus,
                           "screen": call.shares[user_id].session if user_id in call.shares else None} for user_id, side in call.sides.items()]
                for side in call.sides.values():
                    side.send({"type": "people", "people": people})
            else:
                asyncio.get_running_loop().call_later(0.2, call.wake.set)
        pending, call.pending = call.pending, {}
        pieces = {user_id: b"".join(uuid.UUID(user_id).bytes + len(data).to_bytes(2, "big") + data for data in sound)
                  for user_id, sound in pending.items()}
        everything = b"".join(pieces.values())
        for user_id, side in call.sides.items():
            bundle = everything if user_id not in pieces else b"".join(
                piece for speaker, piece in pieces.items() if speaker != user_id)
            if bundle:
                side.send(bundle)


async def finish(call, reason):
    if CALLS.pop(call.id, None) is None:
        return  # it already ended
    call.wake.set()  # so deliver() stops
    await asyncio.to_thread(call.changed, call.chat_id)
    sides, call.sides = call.sides, {}
    await asyncio.gather(*(side.close(reason) for side in sides.values()),
                         *(share.close() for share in list(call.shares.values())))


async def leave(call, user_id, side, reason):
    """After someone hung up or lost their connection. A call ends when only one person is left."""
    if call.sides.get(user_id) is not side:
        return
    del call.sides[user_id]
    if user_id in call.shares:
        await call.shares[user_id].close()
    for share in list(call.shares.values()):
        if user_id in share.viewers:
            await share.viewers[user_id].close()
    if len(call.sides) <= 1:
        await finish(call, reason)
    else:
        call.people_change()


async def decline(call, user_id):
    """Turns a call down, or cancels one you started that nobody has answered."""
    if call.id not in CALLS or user_id in call.sides and call.answered:
        return
    if user_id == call.starter and not call.answered:
        await finish(call, "hung up")
    elif user_id == call.other and not call.answered:
        await finish(call, "declined")
    else:  # in a group it keeps ringing for the others
        call.declined.add(user_id)
        await asyncio.to_thread(call.changed, call.chat_id)


async def join(socket, call, user_id, token, session, opus=False):
    """Runs one person's side of a call until they leave it."""
    side = Side(socket, token, session, opus)
    if call is None or call.id not in CALLS:
        await side.close("hung up")
        return
    if user_id in call.sides:
        await side.close("elsewhere")
        return
    if any(user_id in other.sides for other in CALLS.values()):
        await side.close("busy")
        return
    call.sides[user_id] = side
    call.people_change()
    if len(call.sides) > 1 and not call.answered:
        call.answered = True
        await asyncio.to_thread(call.changed, call.chat_id)  # so it stops ringing on their other devices
    reason, budget, last = "dropped", PIECES_PER_SECOND, monotonic()
    try:
        while True:
            message = await socket.receive()
            if message["type"] != "websocket.receive":
                break
            data = message.get("bytes")
            if data is None or len(data) > MAX_FRAME:  # any text means they're hanging up
                reason = "hung up"
                break
            now = monotonic()
            budget, last = min(PIECES_PER_SECOND * 2, budget + (now - last) * PIECES_PER_SECOND), now
            if budget >= 1:  # more than that can't be sound
                budget -= 1
                call.hear(user_id, data)
    except RuntimeError:
        pass  # it was closed while this was waiting
    finally:
        await leave(call, user_id, side, reason)
        side.writer.cancel()


# ---------- screens ----------
# Each shared screen, and each person watching one, has a connection of its own.

class Viewer:
    """Someone watching a screen. If they can't keep up, they skip ahead to the next whole picture."""

    def __init__(self, socket, share, video):
        self.socket, self.share = socket, share
        self.video = video  # which kinds of video their app can show. A share uses what everyone can
        self.queue, self.waiting = asyncio.Queue(), 0  # how many bytes are in it
        self.behind = True  # updates only make sense after a whole picture
        self.writer = asyncio.create_task(self.write())

    def show(self, data):
        if data[:1] == b"\2":  # sound, which doesn't depend on what came before
            if self.waiting < MAX_PICTURES_WAITING // 4:
                self.waiting += len(data)
                self.queue.put_nowait(data)
            return
        if data[:1] == b"\1" and self.waiting < MAX_PICTURES_WAITING:
            self.behind = False
        elif self.waiting > MAX_PICTURES_WAITING:
            self.behind = True
        if not self.behind:
            self.waiting += len(data)
            self.queue.put_nowait(data)

    async def write(self):
        try:
            while True:
                data = await self.queue.get()
                await self.socket.send_bytes(data)
                self.waiting -= len(data)
                if self.behind and not self.waiting:  # caught up, so it can start again
                    self.share.ask_for_whole()
        except Exception:
            pass  # they disconnected, which the reading side notices

    async def close(self):
        self.writer.cancel()
        await _goodbye(self.socket)


class Share:
    def __init__(self, socket, session):
        self.socket, self.session = socket, session
        self.viewers = {}  # user ID -> Viewer
        self.asked, self.asking = 0, None

    def count(self):
        """What their app needs to know about who's watching."""
        return {"type": "viewers", "count": len(self.viewers),
                "video": min((viewer.video for viewer in self.viewers.values()), default=0)}

    def ask_for_whole(self):
        """Asks their app for a whole picture, but not too often, because they're big."""
        if self.asking is None or self.asking.done():
            self.asking = asyncio.create_task(self._ask())

    async def _ask(self):
        await asyncio.sleep(max(0, self.asked + 2 - monotonic()))
        self.asked = monotonic()
        await self.say({"type": "whole"})

    async def say(self, message):
        try:
            await asyncio.wait_for(self.socket.send_text(json.dumps(message)), 5)
        except Exception:
            pass  # they disconnected, which the reading side notices

    async def close(self):
        if self.asking:
            self.asking.cancel()
        await asyncio.gather(_goodbye(self.socket), *(viewer.close() for viewer in list(self.viewers.values())))


async def _goodbye(socket):
    try:
        await asyncio.wait_for(socket.send_text(json.dumps({"type": "ended"})), 3)
        await asyncio.wait_for(socket.close(), 3)
    except Exception:
        pass  # already gone


async def share_screen(socket, call, user_id, session):
    """Runs one shared screen until it stops. Only people who are in the call can share."""
    if call is None or user_id not in call.sides or len(call.shares) - (user_id in call.shares) >= MAX_SHARES:
        await _goodbye(socket)
        return
    before = call.shares.get(user_id)
    call.shares[user_id] = share = Share(socket, session)
    if before:  # they switched between their screen and camera, and the last one is still closing
        await before.close()
    call.people_change()
    budget, last = MAX_SHARE_BYTES, monotonic()
    try:
        while True:
            message = await socket.receive()
            data = message.get("bytes")
            if message["type"] != "websocket.receive" or not data or len(data) > MAX_PICTURE:
                break
            now = monotonic()
            budget, last = min(MAX_SHARE_BYTES, budget + (now - last) * MAX_SHARE_BYTES) - len(data), now
            if budget < 0:  # slows them down instead of stopping them
                await asyncio.sleep(-budget / MAX_SHARE_BYTES)
            for viewer in list(share.viewers.values()):
                viewer.show(data)
    except RuntimeError:
        pass  # it was closed while this was waiting
    finally:
        if call.shares.get(user_id) is share:
            del call.shares[user_id]
        await share.close()
        call.people_change()


async def watch_screen(socket, call, user_id, sharer, video=0):
    """Shows someone's screen or camera to one person until they've seen enough."""
    share = call.shares.get(sharer) if call else None
    if share is None or user_id not in call.sides or user_id in share.viewers:
        await _goodbye(socket)
        return
    share.viewers[user_id] = viewer = Viewer(socket, share, video)
    await share.say(share.count())
    share.ask_for_whole()
    try:
        while (await socket.receive())["type"] == "websocket.receive":
            pass
    except RuntimeError:
        pass
    finally:
        if share.viewers.get(user_id) is viewer:
            del share.viewers[user_id]
        await viewer.close()
        await share.say(share.count())