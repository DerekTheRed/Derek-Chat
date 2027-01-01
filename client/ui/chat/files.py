"""Photos and files: sending, showing and saving them."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog

import backend
from backend import CHAT_IDS, extension, last_seen_label, safe_name
from ui.files import color_code, file_kind, in_app_folder, mark_downloaded, read_upload, save_place, send_upload
from ui.images import decode_photo, photo_pixmap, profile_photo
from ui.pages import CHAT
from utils.file_kinds import decode_text, file_size, is_media, MAX_TEXT_BYTES

MAX_COLORED = 400_000  # characters. Longer files are shown in one color


class FilesPart:
    """Part of ChatWindow, which has everything that this uses."""

    def fill_photo(self, bubble, message):
        """Shows a photo, downloading it first if needed."""
        message_id, data = message["id"], self.photos.get(message["id"])
        if data:
            image = decode_photo(data)
            if image.isNull():
                bubble.setText("Couldn't display this photo")
            else:
                bubble.setPixmap(photo_pixmap(image, bubble.width(), bubble.height(),
                                              self.devicePixelRatioF(), 12))
            return
        bubble.setText("Loading…")
        item = self.contacts.currentItem()
        if message_id in self.loading or not item:
            return
        self.loading.add(message_id)

        def done(future):
            self.loading.discard(message_id)
            result = None if future.exception() else future.result()
            if result:
                self.photos[message_id] = result
            # The chat may have been closed or redrawn since, so find it again
            for shown, (label, _) in zip(self.shown[self.first:], self.bubbles):
                if shown["id"] == message_id:
                    if result:
                        self.fill_photo(label, shown)
                    else:
                        label.setText("Couldn't load. Select to try again.")

        self.run_job(done, backend.load_image, CHAT_IDS[item.text()], message_id, message["image"])

    def open_photo(self, message):
        """Shows a photo as big as the window, or tries loading it again."""
        data = self.photos.get(message["id"])
        if not data and message["image"]["expired"]:
            return
        if not data:
            for shown, (label, _) in zip(self.shown[self.first:], self.bubbles):
                if shown["id"] == message["id"]:
                    self.fill_photo(label, shown)
            return
        image = decode_photo(data)
        if image.isNull():
            return
        self.open_viewer(message, lambda: self.viewer.show_photo(image))

    def open_profile_photo(self):
        """Zooms in on the photo at the top of the chat."""
        item = self.contacts.currentItem()
        if item:
            self.zoom_profile_photo(item.text())

    def open_my_photo(self):
        if not self.zoom_profile_photo(backend.USERNAME):
            self.leave_chat()
            self.open_account()  # where you can add one

    def zoom_profile_photo(self, name):
        """Shows someone's photo as big as it reasonably goes. Returns False if they don't have one."""
        image = profile_photo(name).toImage()
        if image.isNull():
            return False
        size = round(360 * self.devicePixelRatioF())  # profile photos are small, so enlarge them a bit
        if max(image.width(), image.height()) < size:
            image = image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.viewer.open(None, name, "Profile photo")
        self.viewer.show_photo(image, can_save=False)
        return True

    def viewer_closed(self):
        page = self.area.currentWidget()
        (self.input if self.area.currentIndex() == CHAT else page).setFocus()

    def open_viewer(self, message, fill):
        """Opens the viewer for something in this chat. fill() shows it."""
        media = self.media_messages()
        place = next((i for i, m in enumerate(media) if m["id"] == message["id"]), 0)
        day = last_seen_label(message["at"])  # or just the time, if it was today
        details = ["You" if message["mine"] else message["sender"] or self.name.text(),
                   message["time"] if day == message["time"] else f"{day}, {message['time']}"]
        if message["file"]:
            details.append(file_size(message["file"]["size"]))
        if len(media) > 1:
            details.append(f"{place + 1} of {len(media)}")
        self.viewer.open(message["id"], message["file"]["name"] if message["file"] else "Photo", " · ".join(details),
                         place > 0, place < len(media) - 1)
        fill()

    def fill_viewer(self, message, data):
        """Shows what was downloaded for a message."""
        if message["image"]:
            image = decode_photo(data)
            if image.isNull():
                self.viewer.show_failure("Couldn't display this photo")
            else:
                self.viewer.show_photo(image)
            return
        name = message["file"]["name"]
        if file_kind(message["file"]) != "text":
            if is_media(data, extension(name)):
                self.viewer.play(data, name)
            else:
                self.viewer.save_button.show()
                self.viewer.show_failure("This file doesn't match its name, so it can't be opened here. You can still save it.")
            return
        text = decode_text(data) if len(data) <= MAX_TEXT_BYTES else None
        if text is None:
            self.viewer.save_button.show()
            self.viewer.show_failure("This can't be shown as text, but you can still save it")
            return
        shown = self.viewer.read(text, name)

        def color(future):
            lines, problem = (None, "something went wrong") if future.exception() else future.result()
            if self.viewer.showing != message["id"] or self.viewer.kind != "text":  # you've moved on
                return
            if lines:
                self.viewer.reader.color(lines)
            elif problem:
                self.viewer.say(f"Couldn't color this file, because {problem}", problem=True)

        if len(shown) <= MAX_COLORED:
            self.run_job(color, color_code, shown, name)

    def media_messages(self):
        """Everything in this chat that the viewer can show, oldest first."""
        return [m for m in self.shown or []
                if m["image"] and (m["id"] in self.photos or not m["image"]["expired"])
                or m["file"] and file_kind(m["file"])
                and (m["id"] == self.last_file[0] or not m["file"]["expired"])]

    def viewed(self):
        """The message in the viewer, or None."""
        return next((m for m in self.shown or [] if m["id"] == self.viewer.showing), None) if self.viewer.showing else None

    def step_media(self, way):
        """Goes to the next or previous thing the viewer can show."""
        media, item = self.media_messages(), self.contacts.currentItem()
        place = next((i for i, m in enumerate(media) if m["id"] == self.viewer.showing), None)
        if place is None or not item or not 0 <= place + way < len(media):
            return
        message = media[place + way]
        message_id = message["id"]
        here = self.photos.get(message_id) if message["image"] else \
            self.last_file[1] if self.last_file[0] == message_id else None

        if here:
            self.open_viewer(message, lambda: self.fill_viewer(message, here))
            return
        self.open_viewer(message, lambda: None)  # says it's loading

        def done(future):
            data = None if future.exception() else future.result()
            if data and message["image"]:
                self.photos[message_id] = data
            elif data:
                self.last_file = message_id, data
            if self.viewer.showing == message_id and self.viewer.isVisible():  # you haven't moved on
                self.fill_viewer(message, data) if data else self.viewer.show_failure("Couldn't load this. Check your connection and try again.")

        self.run_job(done, backend.load_image, CHAT_IDS[item.text()], message_id, message["image"] or message["file"])

    def check_viewer(self):
        """After the chat changed. Closes the viewer if what's in it was deleted."""
        if not self.viewer.showing or not self.viewer.isVisible():
            return
        ids = [m["id"] for m in self.media_messages()]
        if self.viewed() is None:
            self.viewer.finish()
            self.show_error("That message was deleted")
        elif self.viewer.showing in ids:
            place = ids.index(self.viewer.showing)
            self.viewer.show_arrows(place > 0, place < len(ids) - 1)

    def copy_media(self):
        if self.viewer.kind == "text":  # what you've selected, or all of it
            QApplication.clipboard().setText(self.viewer.reader.selected() or self.viewer.text)
            self.viewer.say("Copied")
            return
        message = self.viewed()
        photo = message and self.photos.get(message["id"])
        if photo:
            QApplication.clipboard().setImage(decode_photo(photo))
            self.viewer.say("Copied")

    def save_media(self):
        message = self.viewed()
        if not message:
            return
        self.viewer.set_full(False)  # or the file picker could open behind it
        if message["image"] and message["id"] in self.photos:
            self.save_photo(self.photos[message["id"]])
        elif message["file"] and self.last_file[0] == message["id"]:
            self.save_file(self.last_file[1], message["file"]["name"])
        self.viewer.setFocus()

    def choose_file(self):
        if self.contacts.currentItem():
            path, _ = QFileDialog.getOpenFileName(self, "Send a photo or file")
            if path:
                self.offer_files([(path, safe_name(path))])

    def offer_files(self, files):
        """Asks before sending each one. files is a list of (path or image, name)."""
        item = self.contacts.currentItem()
        if not item:
            return
        if self.editing:
            self.show_error("Finish editing your message first")
            return
        reply_to = self.replying["id"] if self.replying else None
        for source, name in files:
            # The chat is kept, in case you switch to another one while it sends
            self.to_send.append((source, name, item.text(), CHAT_IDS[item.text()], reply_to))
            reply_to = None  # only the first one is the reply
        self.next_file()

    def next_file(self):
        """Reads the next file you want to send, then asks about it."""
        if not self.to_send or self.preparing or self.sending or self.on_confirm:
            return
        source, name, contact, chat_id, reply_to = self.to_send.pop(0)
        self.preparing = True
        self.photo_button.setEnabled(False)
        self.show_error(f"Preparing {name}…", working=True)

        def prepared(future):
            self.preparing = False
            self.photo_button.setEnabled(True)
            self.show_error(None)
            item = self.contacts.currentItem()
            if not item or CHAT_IDS.get(item.text()) != chat_id:  # you've left the chat
                self.next_file()
                return
            if future.exception():
                problem = future.exception()
                self.show_error(str(problem) if type(problem) is ValueError else "Couldn't open that file")
                self.next_file()
                return
            size, original, stripped = future.result()

            def send():
                strip = self.confirm_option.isChecked()
                self.start_sending(name, send_upload, stripped if strip else original, name, chat_id,
                                   self.set_progress, reply_to, strip)

            self.confirm_text.ensurePolished()  # so it measures with the right font
            # A long name has nowhere to wrap, so it would run over the card's edges
            shown = self.confirm_text.fontMetrics().elidedText(name, Qt.ElideMiddle, 300)
            text = f"{shown} ({file_size(size)}) will be sent to {contact}."
            if not stripped:
                text += " It may have metadata, like its author or location, which can't be removed from this type of file."
            self.ask("Send file?", text, send, "Send", "send", cancel=self.next_file,
                     option=("Remove metadata", bool(stripped), bool(stripped and original)))

        self.run_job(prepared, read_upload, source, name)

    def set_progress(self, done):
        self.progress = done  # called from the background, so it only leaves a note

    def start_sending(self, name, work, *args):
        self.photo_button.setEnabled(False)
        self.sending, self.progress = name, 0
        self.stop_replying()

        def done(future):
            self.photo_button.setEnabled(True)
            self.sending = None
            self.show_error("Couldn't send that. Try again." if future.exception() else future.result())
            self.refresh()
            self.next_file()

        self.run_job(done, work, *args)

    def fill_file(self, bubble, message):
        """A file's name and size, or how its download is going."""
        file = message["file"]
        name = bubble.fontMetrics().elidedText(file["name"], Qt.ElideMiddle, 230)
        action = {"text": "read", None: "save"}.get(file_kind(file), "play")
        if file["expired"] and self.last_file[0] != message["id"]:
            bubble.setText(f"{name}\n{file_size(file['size'])} · Expired")
            return
        state = self.file_states.get(message["id"], f"{file_size(file['size'])} · Select to {action}")
        bubble.setText(f"{name}\n{state}")

    def set_file_state(self, message_id, state):
        if state:
            self.file_states[message_id] = state
        else:
            self.file_states.pop(message_id, None)
        shown = self.find_shown(message_id)
        if shown:
            self.fill_file(shown[1], shown[0])

    def get_file(self, message, ready):
        """Downloads a file if needed, then calls ready(data)."""
        message_id, item = message["id"], self.contacts.currentItem()
        if self.last_file[0] == message_id:
            ready(self.last_file[1])
            return
        if message_id in self.loading or not item or message["file"]["expired"]:
            return
        self.loading.add(message_id)
        self.set_file_state(message_id, "Downloading…")

        def done(future):
            self.loading.discard(message_id)
            data = None if future.exception() else future.result()
            self.set_file_state(message_id, None if data else "Couldn't load. Select to try again.")
            if data:
                self.last_file = message_id, data  # only the latest, since files can be big
                if self.find_shown(message_id) and self.window().isVisible():  # you're still here
                    ready(data)

        self.run_job(done, backend.load_image, CHAT_IDS[item.text()], message_id, message["file"])

    def open_file(self, message):
        if file_kind(message["file"]):
            self.get_file(message, lambda data: self.open_viewer(message, lambda: self.fill_viewer(message, data)))
        else:
            self.get_file(message, lambda data: self.save_file(data, message["file"]["name"]))

    def save_file(self, data, name):
        path, _ = QFileDialog.getSaveFileName(self, "Save file", save_place(name))
        if path:
            self.write_file(path, data)

    def write_file(self, path, data):
        if in_app_folder(path):
            error = "Files can't be saved in the app's own folder. Choose another one."
        else:
            try:
                Path(path).write_bytes(data)
                mark_downloaded(path)
                error = None
            except OSError:
                error = "Couldn't save it to that location"
        if self.viewer.isVisible():
            self.viewer.say(error or "Saved", problem=bool(error))
        elif error:
            self.show_error(error)

    def save_photo(self, data):
        ending = "png" if data.startswith(b"\x89PNG") else "jpg"
        path, _ = QFileDialog.getSaveFileName(self, "Save photo", save_place(f"photo.{ending}"), f"Image (*.{ending})")
        if path:
            self.write_file(path, data)
