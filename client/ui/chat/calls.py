"""Calls. There's at most one at a time. It has a row at the top of your chats, and a page that opens like one."""
from time import monotonic

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget,
)

import backend
from backend import CHAT_IDS, safety_number, STATUS
from media import screen, sound, voice
from paths import ASSETS
from ui.contacts import ContactDelegate, IN_CALL, STATE, SUBTITLE
from ui.icons import icon_button
from ui.images import avatar, photo_pixmap
from ui.multimedia import QSoundEffect
from ui.pages import CALL, CALL_MENU
from ui.style import FOOTER, HEADER, RED
from ui.widgets import build_page, DeviceSettings, line, note, popup_menu, push, side_by_side, volume_row
from ui.workers import WORKERS

RINGTONE = ASSETS / "ring.wav"
PREVIEW = 150  # how tall the picture of your own camera is, in pixels
CALL_SOUNDS = ("join", "leave", "share", "end")  # also in there, for when that happens in a call


class CallsPart:
    """Part of ChatWindow, which has everything that this uses."""

    # Calls. There's at most one at a time. It has a row at the top of your chats, and a page that opens like one
    def call_card(self):
        """The row at the top of the chats. It's a list of one, so it looks and works just like they do,
        but stays in view when you scroll."""
        self.voice = None  # the sound of the call you're in
        self.call = {}  # what's shown: "id", "chat_id", "name", "caller", and "secret" once you've joined
        self.call_people = []  # user IDs of everyone in it, including you
        self.call_rows = {}  # user ID -> (row, name label, View button) for the others
        self.call_screens = {}  # user ID -> session, for everyone sharing their screen
        self.share = None  # your own shared screen or camera
        self.watching = None  # (user ID, ScreenWatch, session) for the screen you're looking at
        self.new_volumes = {}  # user ID -> percent, until they're saved
        self.incoming = False  # True while someone's call is ringing here
        self.talking_since = None
        self.calls_done = set()  # IDs of calls you've answered or declined, which shouldn't ring again
        self.ring = None
        if QSoundEffect and RINGTONE.exists():
            self.ring = QSoundEffect(self)
            self.ring.setSource(QUrl.fromLocalFile(str(RINGTONE)))
            self.ring.setLoopCount(-2)  # until it's stopped
        self.call_sounds = {}  # name -> QSoundEffect
        for name in CALL_SOUNDS:
            path = RINGTONE.with_name(f"{name}.wav")
            if QSoundEffect and path.exists():
                self.call_sounds[name] = QSoundEffect(self)
                self.call_sounds[name].setSource(QUrl.fromLocalFile(str(path)))
        self.call_row = QListWidget()
        self.call_row.setItemDelegate(ContactDelegate(self.call_row))
        self.call_row.setMouseTracking(True)
        self.call_row.setFocusPolicy(Qt.NoFocus)
        self.call_row.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.call_row.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.call_row.setFixedHeight(54)
        self.call_row.addItem(QListWidgetItem(avatar(backend.USERNAME), ""))
        self.call_row.item(0).setData(STATE, "invite")  # blue, like invites
        self.call_row.item(0).setData(IN_CALL, True)
        self.call_row.itemClicked.connect(self.open_call)
        self.call_row.hide()
        self.call_timer = QTimer(self)
        self.call_timer.timeout.connect(self.show_call_time)
        return self.call_row

    def call_page(self):
        """Laid out like a chat, with a bar at the top and the buttons in one at the bottom."""
        self.sound_devices = None  # tells us when something is plugged in or out
        self.call_photo = QLabel()
        self.call_photo.setFixedSize(36, 36)
        self.call_name = QLabel(objectName="title")
        self.call_name.setTextFormat(Qt.PlainText)
        self.call_note = QLabel(objectName="muted")
        self.call_note.setTextFormat(Qt.PlainText)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        titles.addStretch()
        titles.addWidget(self.call_name)
        titles.addWidget(self.call_note)
        titles.addStretch()
        header = QHBoxLayout()
        header.setContentsMargins(14, 0, 14, 0)
        header.setSpacing(10)
        header.addWidget(self.call_photo)
        header.addLayout(titles, 1)
        self.call_status = QLabel(objectName="title")
        self.call_status.setTextFormat(Qt.PlainText)  # it can have someone's name in it
        header.addWidget(self.call_status)
        menu = icon_button("dots", "Call settings")
        menu.clicked.connect(self.open_call_menu)
        header.addWidget(menu)
        top = QWidget()
        top.setFixedHeight(HEADER)
        top.setLayout(header)

        self.save_volumes = QTimer(self)  # once you stop dragging, instead of at every step
        self.save_volumes.setSingleShot(True)
        self.save_volumes.setInterval(500)
        self.save_volumes.timeout.connect(self.volumes_changed)

        rows = QWidget()
        holder = QVBoxLayout(rows)
        holder.setContentsMargins(0, 0, 0, 0)
        self.call_list = QVBoxLayout()
        self.call_list.setSpacing(6)
        holder.addLayout(self.call_list)
        holder.addStretch()
        self.call_scroll = QScrollArea(widgetResizable=True)
        self.call_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.call_scroll.setWidget(rows)
        self.call_empty = note("Nobody else is here yet.")
        body = QWidget()
        form = QVBoxLayout(body)
        form.setContentsMargins(14, 12, 14, 12)
        form.addWidget(self.call_empty, 1, Qt.AlignVCenter)
        form.addWidget(self.call_scroll, 1)
        self.call_preview = QLabel(alignment=Qt.AlignCenter)  # your own camera, while it's on
        self.call_preview.setFixedHeight(PREVIEW)
        self.call_preview.hide()
        form.addWidget(self.call_preview)
        self.preview_timer = QTimer(self)
        self.preview_timer.timeout.connect(self.show_preview)

        self.answer_button = push("Answer", self.answer_call, "send")
        self.call_mute = push("Mute", self.toggle_call_mute)
        self.share_button = push("Screen share", lambda: self.toggle_share(False))
        self.camera_button = push("Camera", lambda: self.toggle_share(True))
        self.hang_up_button = push("Hang up", self.hang_up, "danger")
        bar = QWidget()
        bar.setFixedHeight(FOOTER)
        bar.setStyleSheet("QPushButton { padding: 0 6px; }")  # so four of them fit
        buttons = side_by_side(self.answer_button, self.call_mute, self.share_button, self.camera_button, self.hang_up_button)
        buttons.setContentsMargins(12, 0, 12, 0)
        bar.setLayout(buttons)

        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(top)
        column.addWidget(line())
        column.addWidget(body, 1)
        column.addWidget(line())
        column.addWidget(bar)
        return page

    def call_menu(self):
        """What the three dots in a call open."""
        self.call_audio = DeviceSettings(wide=True)
        self.call_audio.changed.connect(self.change_audio)
        self.call_number = QLabel(objectName="safety", alignment=Qt.AlignHCenter)
        self.call_number.setTextInteractionFlags(Qt.TextSelectableByMouse)  # so it can be copied
        self.call_number_title, self.call_number_help = note("Safety number"), note()
        return build_page("Call settings", [
            [self.call_audio], [self.call_number_title, self.call_number, self.call_number_help]], self.open_call, width=460)

    def open_call_menu(self):
        name = self.call["name"]
        number = safety_number(name)  # calls use the chat's key, so this covers them too
        self.call_number.setText(number or "")
        self.call_number_help.setText(self.safety_help(name))
        for label in (self.call_number_title, self.call_number, self.call_number_help):
            label.setVisible(bool(number))
        self.call_audio.load()
        self.open_page(CALL_MENU)

    def open_call(self):
        self.leave_chat()
        self.open_page(CALL)

    def call_page_shown(self, index):
        """Highlights the call's row while its page is open, like the open chat's."""
        here = index in (CALL, CALL_MENU)
        self.call_row.setCurrentRow(0 if here else -1)
        if not here:
            self.call_row.clearSelection()

    def set_up_call(self):
        """Gets the page's settings ready for a new call."""
        if self.sound_devices is None:
            self.sound_devices = voice.QMediaDevices(self)
            self.sound_devices.audioInputsChanged.connect(self.devices_changed)
            self.sound_devices.audioOutputsChanged.connect(self.devices_changed)
            self.sound_devices.videoInputsChanged.connect(self.devices_changed)
        self.call_problem = ""
        self.screens_known = False  # so there's no sound for screens that were shared before you joined
        self.show_people([])

    def play_call_sound(self, name):
        """Plays one of CALL_SOUNDS on the speakers you chose for calls."""
        effect = self.call_sounds.get(name)
        if effect:
            speaker = voice.find_device(False, backend.CLIENT["speaker"])
            if effect.audioDevice() != speaker:
                effect.setAudioDevice(speaker)
            effect.play()

    def devices_changed(self):
        self.call_audio.load()
        self.audio_settings.load()
        if self.voice:
            self.voice.adjust()

    def change_audio(self, changes):
        """You changed your microphone, speakers, camera or volume, here or in settings."""
        if "camera" in changes:
            if self.share and self.share.camera:  # switches to the new one
                self.share.stop()
                self.toggle_share(True)
        elif self.voice:
            self.voice.adjust(**changes)

    def change_person_volume(self, user_id, value):
        self.new_volumes[user_id] = value
        if self.voice:
            self.voice.adjust(volumes={user_id: value})
        self.save_volumes.start()

    def volumes_changed(self):
        volumes, self.new_volumes = self.new_volumes, {}
        backend.set_call_volumes(volumes)

    def person_name(self, user_id):
        if self.call["group"]:
            return backend.NAMES.get(user_id, "Someone")
        return self.call["name"]

    def show_people(self, people):
        """Updates the list of who's in the call. people includes you."""
        self.call_people = people
        others = [user_id for user_id in people if user_id != backend.MY_ID]
        for user_id in set(self.call_rows) - set(others):
            row, *_ = self.call_rows.pop(user_id)
            row.hide()
            row.deleteLater()
        for user_id in others:
            if user_id not in self.call_rows:
                self.add_call_row(user_id)
        self.call_empty.setVisible(not others)
        self.call_scroll.setVisible(bool(others))
        self.show_call_note()

    def add_call_row(self, user_id):
        name = self.person_name(user_id)
        row = QFrame(objectName="device")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 6, 14, 6)
        layout.setSpacing(10)
        picture = QLabel()
        picture.setPixmap(avatar(name, user_id if self.call["group"] else None).pixmap(
            QSize(28, 28), self.devicePixelRatioF()))
        label = QLabel()
        label.setTextFormat(Qt.PlainText)
        label.setFixedWidth(130)
        self.set_elided(label, name, 130)
        view = push("View", lambda: self.watch(user_id), "send")
        view.setVisible(user_id in self.call_screens)
        slider, volume = volume_row(lambda value: self.change_person_volume(user_id, value))
        slider.blockSignals(True)  # it isn't being changed, only shown
        slider.setValue(backend.call_volume(user_id))
        slider.blockSignals(False)
        volume.itemAt(1).widget().setText(f"{slider.value()}%")
        layout.addWidget(picture)
        layout.addWidget(label)
        layout.addWidget(view)
        layout.addLayout(volume, 1)
        self.call_list.addWidget(row)
        self.call_rows[user_id] = row, label, view

    # Screen sharing
    def toggle_share(self, camera):
        """Starts or stops sharing your camera, or your screen. It's one or the other, so starting one stops
        the other."""
        if self.share and self.share.camera == camera:
            self.share.stop()
            return
        if camera:
            target = screen.find_camera(backend.CLIENT["camera"])
            if target is None:
                self.show_call_problem("No camera found")
                return
        else:
            target, choices = None, screen.choices()
            if choices is not None:  # otherwise the system asks
                position = self.share_button.mapToGlobal(QPoint(0, -12 - 32 * len(choices)))
                picked = popup_menu(self.share_button, position, list(choices))
                if not picked or not self.voice:
                    return
                target = choices[picked]
        if self.share:
            self.share.stop()
        self.call_problem = ""
        self.share = screen.ScreenShare(self, camera, target, backend.CLIENT["share_sound"], backend.LIMITS, backend.SERVER,
                                        backend.TOKEN, self.call["secret"], self.call["id"], backend.MY_ID)
        self.share.ended.connect(self.share_ended)
        self.voice.adjust(screen=self.share.session_key)  # so the others know that it's really from you
        self.show_share()

    def show_preview(self):
        image = self.share.preview() if self.share else None
        if image is not None and self.area.currentIndex() == CALL:
            space = self.call_preview.width(), PREVIEW
            # Mirrored, because that's how people are used to seeing themselves
            self.call_preview.setPixmap(photo_pixmap(image.mirrored(True, False), *space, self.devicePixelRatioF(), 12))

    def share_ended(self, problem):
        self.share = None
        if self.voice:
            self.voice.adjust(screen=None)
        self.call_problem = problem
        self.show_share()

    def show_share(self):
        camera = bool(self.share and self.share.camera)
        self.call_preview.setVisible(camera)
        self.preview_timer.start(66) if camera else self.preview_timer.stop()
        if not camera:
            self.call_preview.clear()
        self.share_button.setText("Stop sharing" if self.share and not self.share.camera else "Screen share")
        self.camera_button.setText("Stop camera" if self.share and self.share.camera else "Camera")
        self.show_call_note()

    def screens_changed(self, screens):
        """Someone started or stopped sharing their screen or camera. That includes you."""
        if self.screens_known and screens.items() - self.call_screens.items():
            self.play_call_sound("share")
        self.screens_known = True
        self.show_screens(screens)

    def show_screens(self, screens):
        """Shows View by everyone who's sharing their screen."""
        self.call_screens = screens
        for user_id, (_, _, view) in self.call_rows.items():
            view.setVisible(user_id in screens)
        if self.watching and screens.get(self.watching[0]) != self.watching[2]:
            self.viewer.finish()  # they stopped

    def watch(self, user_id):
        session = self.call_screens.get(user_id)
        if not session or not self.voice:
            return
        self.viewer.open_screen(self.person_name(user_id))
        watching = screen.ScreenWatch(backend.SERVER, backend.TOKEN, self.call["secret"], self.call["id"], user_id, session,
                                      backend.CLIENT["speaker"], self.viewer.loudness_now())
        self.watching = user_id, watching, session
        # Only listened to while it's the one being shown
        watching.shown.connect(lambda image: self.watching and self.watching[1] is watching and self.viewer.show_screen(image))
        watching.started.connect(lambda camera: self.watching and self.watching[1] is watching
                                 and self.viewer.say_about("Camera" if camera else "Screen share"))
        watching.has_sound.connect(lambda: self.watching and self.watching[1] is watching and self.viewer.show_screen_sound())
        watching.ended.connect(lambda: self.watching and self.watching[1] is watching and self.viewer.finish())

    def stop_watching(self):
        if self.watching:
            watching, self.watching = self.watching[1], None
            watching.stop()

    def show_speaking(self, talking):
        """Makes the names of people who are talking blue."""
        for user_id, (_, label, _) in self.call_rows.items():
            label.setStyleSheet("color: #7fb0ff;" if user_id in talking else "")

    def show_call_note(self):
        """The line under the name: what's wrong, or how many people are there."""
        count = len(self.call_people)
        self.call_note.setText(self.call_problem or (("Your camera is on" if self.share.camera else "You're sharing your screen") if self.share else
                                                      f"{count} people in this call" if count > 1 else "Call"))
        self.call_note.setStyleSheet(f"color: {RED};" if self.call_problem else "")

    def show_call(self, status):
        """Updates the row and the page."""
        name, item = self.call["name"], self.call_row.item(0)
        picture, sharp = avatar(name), self.devicePixelRatioF()
        item.setText(name)
        item.setIcon(picture)
        self.call_photo.setPixmap(picture.pixmap(QSize(36, 36), sharp))
        self.call_name.setText(name)
        self.set_call_status(status)
        self.answer_button.setVisible(self.incoming)
        self.call_mute.setVisible(self.voice is not None)
        for button in (self.share_button, self.camera_button):
            button.setVisible(self.voice is not None and screen.AVAILABLE)
            button.setEnabled(self.talking_since is not None)
        self.hang_up_button.setVisible(self.incoming or self.voice is not None)
        self.hang_up_button.setText("Decline" if self.incoming else "Hang up")
        self.call_row.show()

    def set_call_status(self, text):
        self.call_row.item(0).setData(SUBTITLE, text)
        self.call_status.setText(text)

    def show_call_problem(self, problem):
        self.call_problem = problem
        self.show_call_note()

    def show_call_time(self):
        seconds = int(monotonic() - self.talking_since)
        hours, minutes = seconds // 3600, seconds // 60 % 60
        self.set_call_status(f"{hours}:{minutes:02}:{seconds % 60:02}" if hours else f"{minutes}:{seconds % 60:02}")

    def start_call(self):
        """The phone button in a chat. Joins the chat's call if there already is one."""
        item = self.contacts.currentItem()
        if not item:
            return
        name = item.text()
        if self.voice:  # one at a time, so this shows the one you're in
            self.open_call()
            return
        if name in backend.CALLS:
            self.join_call(name, backend.CALLS[name])
            self.open_call()
            return
        call, error = backend.start_call(name)
        if error:
            self.refresh()  # someone might have just started one
            self.show_error(error)
            return
        self.join_call(name, call)
        if not self.voice:
            return
        self.show_call("Calling…")
        self.open_call()
        if self.ring:  # so you can hear that it's ringing for them
            self.ring.play()
        self.add_call_line("call")

    def answer_call(self):
        name = next((n for n, c in backend.CALLS.items() if c["id"] == self.call.get("id")), None)
        if name and self.incoming:
            self.join_call(name, backend.CALLS[name])
        else:
            self.call_over()  # it just ended

    def join_call(self, name, call):
        self.stop_ringing()  # including anyone else's call
        self.calls_done.add(call["id"])
        self.call = {"id": call["id"], "chat_id": CHAT_IDS[name], "name": name, "caller": call["caller"],
                     "group": name in backend.GROUPS}
        secret = backend.call_secret(CHAT_IDS[name], call)
        if secret is None:
            self.call_failed("This call wasn't started by someone in this chat, so it isn't safe to join.")
            return
        self.call["secret"] = secret
        self.set_up_call()
        settings = {"mic": backend.CLIENT["mic"], "speaker": backend.CLIENT["speaker"],
                    "mic_volume": backend.CLIENT["mic_volume"],
                    "volumes": {person: backend.call_volume(person) for person in backend.MEMBERS[name]}}
        self.voice = sound = voice.Voice(backend.SERVER, backend.TOKEN, call["id"], backend.MY_ID, secret,
                                         name in backend.GROUPS, settings)
        self.call_muted = False
        self.call_mute.setText("Mute")
        # Only listened to while it's the current call, because an old one can still be closing
        sound.people.connect(lambda people: self.voice is sound and self.people_changed(people))
        sound.screens.connect(lambda screens: self.voice is sound and self.screens_changed(screens))
        sound.speaking.connect(lambda talking: self.voice is sound and self.show_speaking(talking))
        sound.ended.connect(lambda reason: self.voice is sound and self.call_ended(reason))
        sound.problem.connect(lambda text: self.voice is sound and self.show_call_problem(text))
        self.show_call("Connecting…")

    def people_changed(self, people):
        before, now = set(self.call_people), set(people)
        self.show_people(people)
        if now - before - {backend.MY_ID}:  # or they were here when you joined
            self.play_call_sound("join")
        elif before - now and len(now) > 1:  # otherwise the call ends, which has its own sound
            self.play_call_sound("leave")
        if len(people) > 1 and self.talking_since is None:
            self.start_talking()

    def add_call_line(self, kind):
        """Adds a line to the chat, like "derek started a call". It's encrypted like any message."""
        self.run_job(lambda _: self.refresh_soon(), backend.send_call_line, self.call["chat_id"], kind)

    def start_talking(self):
        self.stop_ringing()
        self.talking_since = monotonic()
        self.show_call("0:00")
        self.call_timer.start(1000)

    def toggle_call_mute(self):
        if self.voice:
            self.call_muted = not self.call_muted
            self.voice.mute(self.call_muted)
            self.call_mute.setText("Unmute" if self.call_muted else "Mute")

    def hang_up(self):
        """Also declines a call that's ringing."""
        if self.voice:
            talking = self.talking_since is not None
            # A call ends when only one person is left, and whoever ends it adds the line saying so
            if len(self.call_people) <= 2 if talking else self.call["caller"] == backend.MY_ID:
                self.add_call_line("call_ended")
            self.voice.hang_up()  # which says goodbye in the background
            self.voice = None
            if not talking:  # in case it hadn't connected yet
                WORKERS.submit(backend.decline_call, self.call["id"])
        elif self.incoming:
            self.calls_done.add(self.call["id"])
            WORKERS.submit(backend.decline_call, self.call["id"])
        self.call_over()

    def call_ended(self, reason):
        """Someone else ended it, or something went wrong."""
        self.voice = None
        if reason in ("elsewhere", "busy"):
            self.call_failed("You're already in this call on another device." if reason == "elsewhere" else
                             "You're already in another call on another device.")
            return
        # Nobody else is left to add these. If someone hung up, their app already did
        mine = self.call["caller"] == backend.MY_ID
        line_to_add = {"dropped": "call_ended", "no answer": mine and "call_missed",
                       "declined": mine and "call_declined"}.get(reason)
        if line_to_add:
            self.add_call_line(line_to_add)
        self.call_over()

    def call_over(self):
        """Puts away the call's row and page."""
        self.stop_ringing()
        self.call_timer.stop()
        if "secret" in self.call:  # you were in it, and not only being called
            self.play_call_sound("end")
        self.talking_since = None
        self.call_row.hide()
        if self.share:
            self.share.stop()
        self.show_screens({})
        if self.save_volumes.isActive():  # you just changed one
            self.save_volumes.stop()
            self.volumes_changed()
        self.call.pop("secret", None)
        self.show_people([])
        if self.area.currentIndex() in (CALL, CALL_MENU):
            self.close_page()  # back to the animation

    def call_failed(self, why):
        chat_id = self.call["chat_id"]
        self.call_over()

        def again():
            self.show_chat(chat_id)
            self.start_call()

        self.ask("Call failed", why, again, "Call again")

    def stop_ringing(self):
        self.incoming = False
        if self.ring:
            self.ring.stop()

    def check_calls(self):
        """Notices calls that started or stopped ringing."""
        calls = {call["id"]: (name, call) for name, call in backend.CALLS.items()}
        if self.incoming:
            name, call = calls.get(self.call["id"], (None, None))
            if call and call["ringing"]:
                self.show_people(call["people"])  # more of the group might have joined
                return
            self.call_over()
            if not call or backend.MY_ID not in call["people"]:  # unless you answered on another device
                self.tell_about_call("Missed call")
        if self.voice or not voice.AVAILABLE:
            return
        for name, call in calls.values():
            if (call["ringing"] and STATUS.get(name) == "ready" and call["id"] not in self.calls_done
                    and backend.call_secret(CHAT_IDS[name], call)):  # so the server can't make things up
                self.call = {"id": call["id"], "chat_id": CHAT_IDS[name], "name": name, "caller": call["caller"],
                     "group": name in backend.GROUPS}
                self.incoming = True
                self.set_up_call()
                self.show_people(call["people"])
                caller = backend.NAMES.get(call["caller"], "Someone") if name in backend.GROUPS else None
                self.show_call(f"{caller} is calling" if caller else "Calling you")
                self.tell_about_call("Incoming call")
                quiet = backend.muted_until(name) is not None or not backend.CLIENT["notifications"]
                if self.ring and backend.CLIENT["sound"] and not quiet:
                    self.ring.play()
                return

    def tell_about_call(self, text):
        name, chat_id = self.call["name"], self.call["chat_id"]
        if backend.muted_until(name) is None:
            self.on_message(name, chat_id, text, False)

    def leave_call(self):
        """For when the app is closing or logging out."""
        self.stop_ringing()
        if self.share:
            self.share.stop()
        self.stop_watching()
        if self.save_volumes.isActive():  # you just changed one
            self.volumes_changed()
        if self.call_audio.saving.isActive() or self.audio_settings.saving.isActive():
            backend.set_client_setting("mic_volume", backend.CLIENT["mic_volume"])
        if self.voice:
            if len(self.call_people) == 2 or not self.talking_since and self.call["caller"] == backend.MY_ID:
                backend.send_call_line(self.call["chat_id"], "call_ended")
            self.voice.hang_up(wait=True)
            self.voice = None
