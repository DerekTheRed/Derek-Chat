"""Catches the screen on Linux with Wayland. It's a program of its own, started by screen.py, so if the
system's screen sharing crashes it can't take the app with it. The system asks what to share, then every new
picture goes to stdout: its width and height, then its pixels. It ends when the app closes its stdin."""
import os
import struct
import sys
import threading

MISSING, CANCELLED, FAILED = 3, 2, 1  # what it says when it ends

PORTAL = "org.freedesktop.portal.Desktop"
SCREENCAST = "org.freedesktop.portal.ScreenCast"
MOUSE = 2  # draws the mouse into the picture


def stop(code, problem=""):
    if problem:
        print(problem, file=sys.stderr, flush=True)
    os._exit(code)  # from any thread, without waiting for the others


def watch_app():
    """The app keeps stdin open for as long as it's sharing."""
    sys.stdin.buffer.read()
    stop(0)


class Capture:
    def __init__(self, width, height, fps):
        self.largest, self.fps = (width, height), fps
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.me = self.bus.get_unique_name()[1:].replace(".", "_")
        self.count, self.session = 0, None
        self.ask("CreateSession", "(a{sv})", (), {"session_handle_token": GLib.Variant("s", "derekchat")}, self.choose)

    def setting(self, name):
        try:
            return self.bus.call_sync(PORTAL, "/org/freedesktop/portal/desktop", "org.freedesktop.DBus.Properties", "Get",
                                      GLib.Variant("(ss)", (SCREENCAST, name)), None, 0, 5000, None).unpack()[0]
        except GLib.Error:
            return 0

    def ask(self, method, kind, values, options, then):
        """Asks the system for something. The answer comes later, after the person has chosen."""
        self.count += 1
        token = f"derekchat{self.count}"

        def answered(_bus, _sender, _path, _interface, _signal, answer):
            self.bus.signal_unsubscribe(listener)
            code, results = answer.unpack()
            if code:
                stop(CANCELLED if code == 1 else FAILED, "" if code == 1 else f"{method} was refused ({code})")
            then(results)

        listener = self.bus.signal_subscribe(PORTAL, "org.freedesktop.portal.Request", "Response",
                                             f"/org/freedesktop/portal/desktop/request/{self.me}/{token}", None, 0, answered)
        options["handle_token"] = GLib.Variant("s", token)
        self.bus.call(PORTAL, "/org/freedesktop/portal/desktop", SCREENCAST, method,
                      GLib.Variant(kind, (*values, options)), None, 0, -1, None, self.asked)

    def asked(self, bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error as error:
            stop(FAILED, f"The system can't share the screen: {error.message}")

    def choose(self, results):
        self.session = results["session_handle"]
        self.bus.signal_subscribe(PORTAL, "org.freedesktop.portal.Session", "Closed", self.session, None, 0,
                                  lambda *_: stop(0))  # stopped from the system's own menu
        options = {"types": GLib.Variant("u", self.setting("AvailableSourceTypes") & 3 or 1),  # screens and windows
                   "multiple": GLib.Variant("b", False)}
        if self.setting("AvailableCursorModes") & MOUSE:
            options["cursor_mode"] = GLib.Variant("u", MOUSE)
        self.ask("SelectSources", "(oa{sv})", (self.session,), options, lambda _: self.ask(
            "Start", "(osa{sv})", (self.session, ""), {}, self.begin))

    def begin(self, results):
        node = results["streams"][0][0]
        answer, files = self.bus.call_with_unix_fd_list_sync(
            PORTAL, "/org/freedesktop/portal/desktop", SCREENCAST, "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (self.session, {})), GLib.VariantType("(h)"), 0, -1, None, None)
        remote, (width, height) = files.get(answer.unpack()[0]), self.largest
        self.pipeline = Gst.parse_launch(
            f"pipewiresrc fd={remote} path={node} do-timestamp=true ! videorate drop-only=true max-rate={self.fps} ! "
            f"videoconvert ! videoscale ! video/x-raw,format=BGRx,width=[16,{width}],height=[16,{height}],"
            "pixel-aspect-ratio=1/1 ! appsink name=out emit-signals=true sync=false max-buffers=1 drop=true")
        self.pipeline.get_by_name("out").connect("new-sample", self.picture)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", lambda _, message: stop(FAILED, str(message.parse_error()[0].message)))
        bus.connect("message::eos", lambda *_: stop(0))
        self.pipeline.set_state(Gst.State.PLAYING)

    def picture(self, out):
        """Runs in the pipeline's own thread. If the app is busy, this waits and the pictures in between are skipped."""
        sample = out.emit("pull-sample")
        shape, buffer = sample.get_caps().get_structure(0), sample.get_buffer()
        width, height = shape.get_value("width"), shape.get_value("height")
        data = buffer.extract_dup(0, buffer.get_size())
        if len(data) == width * height * 4:
            try:
                sys.stdout.buffer.write(struct.pack(">HH", width, height) + data)
                sys.stdout.buffer.flush()
            except OSError:
                stop(0)
        return Gst.FlowReturn.OK


if __name__ == "__main__":
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gio, GLib, Gst
        Gst.init(None)
        if not Gst.ElementFactory.find("pipewiresrc"):
            raise ImportError("GStreamer's PipeWire plugin isn't installed")
    except (ImportError, ValueError) as error:
        stop(MISSING, str(error))
    threading.Thread(target=watch_app, daemon=True).start()
    try:
        capture = Capture(*map(int, sys.argv[1:4]))
    except GLib.Error as error:
        stop(FAILED, error.message)
    # An exception in one of the answers would otherwise only be printed, and nothing would ever happen
    sys.excepthook = lambda kind, error, _: stop(FAILED, f"{kind.__name__}: {error}")
    GLib.MainLoop().run()