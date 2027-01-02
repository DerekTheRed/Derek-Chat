"""The messages in the open chat, and writing them."""
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QGridLayout, QLabel, QVBoxLayout, QWidget

import backend
from backend import send_message
from ui.icons import button_icon
from ui.images import avatar, decode_photo
from ui.style import MUTED
from ui.text import TextBubble
from ui.widgets import HEART, Picture, popup_menu

GROUP_SECONDS = 300  # messages closer together than this share one time, under the last one
FACE = 28  # size of the pictures by messages in groups
PAGE = 30  # messages shown when a chat opens, and added each time you scroll to the top


class MessagesPart:
    """Part of ChatWindow, which has everything that this uses."""

    def show_messages(self, messages):
        bar = self.scroll.verticalScrollBar()
        if self.shown:
            kept = {message["id"] for message in messages if not message.get("typing")}
            if kept <= {message["id"] for message in self.shown}:
                kept = {message["id"] for message in messages}
            self.remove_deleted(kept)  # with something new, whoever is typing goes back under it
        same = self.shown and (
            [(m["id"], m["locked"], bool(m["image"]), bool(m["file"])) for m in messages[:len(self.shown)]]
            == [(m["id"], m["locked"], bool(m["image"]), bool(m["file"])) for m in self.shown])
        if same:
            for i in range(self.first, len(self.shown)):  # edited ones change in place
                if messages[i] != self.shown[i]:
                    bubble, stamp = self.bubbles[i - self.first]
                    self.fill_bubble(bubble, stamp, messages[i])
                    if self.receipt_label and self.receipt_label[0] is stamp:
                        self.receipt_label = stamp, stamp.text()
            new = messages[len(self.shown):]
            # Don't pull you away from older messages, unless you just sent one
            at_bottom = bar.value() >= bar.maximum() - 40
            follow = at_bottom or any(message["mine"] for message in new)
            self.scroll_mode = "bottom" if follow else "stay"
            self.shown = messages
            for message in new:
                self.add_bubble(message)
            self.group_times()
            return
        # Only the newest ones. If this chat was already open, keep as many as were loaded
        count = max(PAGE, len(self.shown) - self.first) if self.shown else PAGE
        self.first = max(0, len(messages) - count)
        self.shown = messages
        self.bubbles = []
        self.receipt_label = None  # the time under your newest message
        page = QWidget()
        self.messages = QVBoxLayout(page)
        self.messages.setContentsMargins(14, 12, 14, 0)
        self.messages.setSpacing(2)
        self.messages.addStretch()  # keeps messages at the bottom
        for message in messages[self.first:]:
            self.add_bubble(message)
        self.group_times()
        self.scroll_mode = "bottom"
        self.building = True  # replacing the page moves the scroll bar to the top for a moment
        self.scroll.setWidget(page)  # replaces the previous page
        bar.setValue(bar.maximum())
        self.building = False

    def remove_deleted(self, remaining):
        """Takes messages off the screen if their ID isn't in `remaining`."""
        gone = [i for i, message in enumerate(self.shown) if message["id"] not in remaining]
        if not gone:
            return
        self.shown = list(self.shown)
        for i in reversed(gone):
            del self.shown[i]
            if i < self.first:  # it wasn't loaded yet
                self.first -= 1
                continue
            bubble, stamp = self.bubbles.pop(i - self.first)
            self.messages.removeWidget(bubble.block)
            bubble.block.hide()
            bubble.block.deleteLater()
        # The receipt goes under your newest message that's left
        self.receipt_label = next(
            ((stamp, message["time"] + (" · edited" if message["edited"] else ""))
             for message, (_, stamp) in zip(reversed(self.shown), reversed(self.bubbles))
             if message["mine"] and not message["event"]), None)
        if self.first and len(self.bubbles) < PAGE:
            self.load_older()  # otherwise there might be too few left to scroll

    def face(self, message):
        """The small picture of whoever sent a message in a group."""
        person = message["sender_id"]
        version = backend.person_picture(person)[0]
        if person not in self.faces or self.faces[person][0] != version:
            picture = avatar(message["sender"], person).pixmap(QSize(FACE, FACE), self.devicePixelRatioF())
            self.faces[person] = version, picture
        return self.faces[person][1]

    def scrolled(self, value):
        """Loads older messages when you get close to the top."""
        if value <= 80 and self.first > 0 and not self.building:
            self.load_older()

    def load_older(self):
        start = max(0, self.first - PAGE)
        older = self.shown[start:self.first]
        self.first = start
        self.scroll_mode = "older"
        for message in reversed(older):  # each one goes above the last
            self.add_bubble(message, older=True)
        self.group_times()

    def group_times(self):
        """Hides the time on messages sent in a row, except the last.
        Also fills in what replies are answering, since that may have been edited or deleted."""
        messages = self.shown[self.first:]
        by_id = {message["id"]: message for message in self.shown}
        in_a_row = False
        for i, (message, (bubble, stamp)) in enumerate(zip(messages, self.bubbles)):
            after = messages[i + 1] if i + 1 < len(messages) else None
            run = (after is not None and (after["mine"], after["sender"], after["event"], after.get("typing"))
                       == (message["mine"], message["sender"], message["event"], message.get("typing"))
                       and (datetime.fromisoformat(after["at"]) - datetime.fromisoformat(message["at"])
                            ).total_seconds() < GROUP_SECONDS)
            stamp.setHidden(message["event"] or (run and not message["edited"]))
            # In groups, says who it's from at the start of each run of messages
            bubble.sender.setHidden(not message["sender"] or in_a_row)
            in_a_row = run
            if message["sender"]:  # their picture goes by the last one
                # Blank rather than hidden on the rest, so they all stay lined up
                bubble.face.setPixmap(QPixmap() if run else self.face(message))
            if message["reply_to"] is not None:
                self.set_elided(bubble.quote, self.describe(by_id.get(message["reply_to"])), 330)
            bubble.quote.setHidden(message["reply_to"] is None)

    def page_grew(self, _, bottom):
        """Keeps the scroll position sensible when messages are added."""
        bar = self.scroll.verticalScrollBar()
        grew, self.old_bottom = bottom - self.old_bottom, bottom
        if self.scroll_mode == "bottom":
            bar.setValue(bottom)
        elif self.scroll_mode == "older":  # stay on the message you were looking at
            bar.setValue(bar.value() + grew)

    def add_bubble(self, message, older=False):
        """Adds a message at the bottom, or at the top if it's an older one."""
        mine = message["mine"]
        side = Qt.AlignHCenter if message["event"] else Qt.AlignRight if mine else Qt.AlignLeft
        if message["event"]:  # not from anyone, so there's nothing to react or reply to
            bubble = QLabel(objectName="event", alignment=Qt.AlignHCenter)
        elif message["image"]:
            bubble = Picture(objectName="picture", alignment=Qt.AlignCenter)
            bubble.setCursor(Qt.PointingHandCursor)
            bubble.clicked.connect(lambda: self.open_photo(message))
        elif message["file"]:
            bubble = Picture(objectName="file")
            bubble.setCursor(Qt.PointingHandCursor)
            bubble.clicked.connect(lambda: self.open_file(message))
        else:
            bubble = TextBubble("mine" if mine else "theirs")
            if message["id"] is not None and not message["locked"]:
                bubble.double_clicked.connect(lambda: self.toggle_reaction(message["id"], HEART))
        if isinstance(bubble, QLabel):
            bubble.setTextFormat(Qt.PlainText)
            bubble.setWordWrap(True)
            bubble.setIndent(0)  # Qt adds a hidden left indent that makes text wrap early
        if not message["event"]:
            bubble.setContextMenuPolicy(Qt.CustomContextMenu)
            bubble.customContextMenuRequested.connect(
                lambda position: self.open_message_menu(bubble, position))
        # Everything about one message, in a grid with their picture on the left in groups
        block = bubble.block = QWidget(self.messages.parentWidget())
        cells = QGridLayout(block)
        cells.setContentsMargins(0, 0, 0, 0)
        cells.setVerticalSpacing(2)
        cells.setHorizontalSpacing(8)
        stamp = QLabel(objectName="time")
        bubble.reactions = QWidget(block)
        grid = QGridLayout(bubble.reactions)
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setSpacing(2)
        self.fill_bubble(bubble, stamp, message)
        bubble.quote = Picture(block, objectName="quote")
        bubble.quote.setTextFormat(Qt.PlainText)
        bubble.quote.setCursor(Qt.PointingHandCursor)
        bubble.quote.clicked.connect(lambda: self.jump_to(message["reply_to"]))
        bubble.quote.hide()  # group_times() shows it if this is a reply
        bubble.sender = QLabel(message["sender"] or "", block, objectName="sender")
        bubble.sender.setTextFormat(Qt.PlainText)
        bubble.sender.hide()  # so does this
        if message["sender"]:
            bubble.face = QLabel(block)
            bubble.face.setFixedSize(FACE, FACE)
            cells.addWidget(bubble.face, 2, 0, Qt.AlignBottom)
        for row, widget in enumerate((bubble.sender, bubble.quote, bubble, bubble.reactions, stamp)):
            cells.addWidget(widget, row, 1, side)
        if mine and not message["event"] and not (older and self.receipt_label):
            if self.receipt_label:  # only the newest one shows a receipt
                old_label, old_time = self.receipt_label
                old_label.setText(old_time)
            self.receipt_label = stamp, stamp.text()  # ends up as your newest one
        self.messages.insertWidget(1 if older else self.messages.count(), block, 0, side)  # 0 is the stretch
        self.bubbles.insert(0 if older else len(self.bubbles), (bubble, stamp))

    def fill_bubble(self, bubble, stamp, message):
        """Puts a message in its bubble. Used again when it's edited."""
        stamp.setText(message["time"] + (" · edited" if message["edited"] else ""))
        self.fill_reactions(bubble.reactions, message)
        if message["image"]:
            width, height = message["image"]["width"], message["image"]["height"]
            if message["image"]["expired"] and message["id"] not in self.photos:
                bubble.setFixedSize(210, 50)
                bubble.setText("This photo has expired")
                return
            scale = min(1, 260 / width, 260 / height)
            # Its final size right away, so nothing jumps when it loads
            bubble.setFixedSize(max(70, round(width * scale)), max(50, round(height * scale)))
            self.fill_photo(bubble, message)
            return
        if message["file"]:
            bubble.ensurePolished()
            bubble.setFixedSize(260, 56)
            self.fill_file(bubble, message)
            return
        text = message["text"]
        if isinstance(bubble, TextBubble):
            bubble.setStyleSheet(f"color: {MUTED};" if message["locked"] and not message.get("typing") else "")
            bubble.show_text(text)
            return
        bubble.setText(text)  # a line about something that happened
        bubble.ensurePolished()
        bubble.setFixedWidth(min(bubble.fontMetrics().horizontalAdvance(text) + 30, 360))
        # Size the height from the wrapped text, or long messages get cut off
        padding, border = 12 * 2, 0
        wrapped = bubble.fontMetrics().boundingRect(
            0, 0, bubble.width() - padding - border, 100000, Qt.TextWordWrap, text)
        bubble.setFixedHeight(wrapped.height() + 7 * 2 + border)

    def show_typing(self):
        """Adds or removes the messages for people who are typing, without asking the server for anything."""
        item = self.contacts.currentItem()
        if item and self.shown is not None:
            messages = [message for message in self.shown if not message.get("typing")]
            messages += backend.typing_messages(item.text(), messages)
            if messages != self.shown:
                self.show_messages(messages)
        if backend.TYPING:
            self.typing_timer.start(500)
        else:
            self.typing_timer.stop()

    def typed(self):
        """Something in the message box changed."""
        item = self.contacts.currentItem()
        writing = item and not self.editing and self.input.hasFocus() and self.input.text().strip()
        self.tell_typing(backend.CHAT_IDS.get(item.text()) if writing else None)

    def tell_typing(self, chat_id):
        if getattr(self, "live", None):
            for text in backend.typing_news(chat_id):
                self.live.say(text)

    def find_shown(self, message_id):
        """(message, bubble) if it's on screen."""
        return next(((message, bubble) for message, (bubble, _)
                     in zip(self.shown[self.first:], self.bubbles) if message["id"] == message_id), None)

    def open_message_menu(self, bubble, position):
        row = next((i for i, (b, _) in enumerate(self.bubbles) if b is bubble), None)
        if row is None:
            return
        message = self.shown[self.first + row]
        if message["locked"]:  # there's nothing to copy, and no way to reply or react
            return
        photo = self.photos.get(message["id"]) if message["image"] else None
        attached = message["image"] or message["file"]
        copied = message["text"] if attached else bubble.selectedText() or message["text"]
        hearted = any(r["mine"] and r["emoji"] == HEART for r in message["reactions"])
        heart = "Remove heart" if hearted else "Heart"
        choices = [heart, "React", "Reply"] if message["id"] is not None else []
        if photo or not attached:
            choices.append("Copy")
        if photo:
            choices += ["Save photo"]
        if message["file"] and not (message["file"]["expired"] and self.last_file[0] != message["id"]):
            choices += ["Save file"]
        if message["mine"] and message["id"] is not None:
            choices += ["Delete"] if attached else ["Edit", "Delete"]
        if not choices:
            return
        chosen = popup_menu(bubble, bubble.mapToGlobal(position), choices)
        if chosen == "Copy" and photo:
            QApplication.clipboard().setImage(decode_photo(photo))
        elif chosen == "Copy":
            QApplication.clipboard().setText(copied)
        elif chosen == "Save photo":
            self.save_photo(photo)
        elif chosen == "Save file":
            self.get_file(message, lambda data: self.save_file(data, message["file"]["name"]))
        elif chosen == heart:
            self.toggle_reaction(message["id"], HEART)
        elif chosen == "React":
            self.open_picker(message)
        elif chosen == "Reply":
            self.start_replying(message)
        elif chosen == "Edit":
            self.start_editing(message)
        elif chosen == "Delete":
            self.confirm_delete(message)

    def describe(self, message):
        """One line about a message, for replies to it."""
        if message is None:
            return "Deleted message"
        who = "You" if message["mine"] else message["sender"] or self.name.text()
        return f"{who}: {' '.join(message['text'].split())}"

    def set_elided(self, label, text, width):
        label.ensurePolished()
        label.setText(label.fontMetrics().elidedText(text, Qt.ElideRight, width))

    def start_replying(self, message):
        self.stop_editing()
        self.replying = message
        self.set_elided(self.reply_text, f"Replying to {self.describe(message)}", 400)
        self.reply_bar.show()
        self.input.setFocus()

    def stop_replying(self):
        self.replying = None
        self.reply_bar.hide()

    def stop_composing(self):
        """Escape in the text box cancels an edit or a reply."""
        if self.editing:
            self.stop_editing()
        else:
            self.stop_replying()

    def jump_to(self, message_id):
        """Scrolls to a message and lights it up for a moment."""
        place = next((i for i, m in enumerate(self.shown) if m["id"] == message_id), None)
        if place is None:  # it was deleted
            return
        while place < self.first:
            self.load_older()
        bubble = self.bubbles[place - self.first][0]

        def still_here():
            return any(b is bubble for b, _ in self.bubbles)

        def show():
            if still_here():
                self.scroll_mode = "stay"
                self.scroll.ensureWidgetVisible(bubble, 0, 150)
                bubble.setStyleSheet("background: #1d3f7a;")
                QTimer.singleShot(1000, lambda: still_here() and bubble.setStyleSheet(""))

        QTimer.singleShot(50, show)  # once any older messages have been laid out

    def show_send_icon(self, saving=False):
        self.send_button.setIcon(button_icon("check" if saving else "send", "#ffffff"))
        self.send_button.setAccessibleName("Save changes" if saving else "Send")

    def start_editing(self, message):
        self.stop_replying()
        if not self.editing:  # keep what you were typing for afterwards
            self.draft = self.input.text()
        self.editing = message
        # A message from before the limit was lowered shouldn't lose its end
        self.input.setMaxLength(max(backend.MAX_MESSAGE_LENGTH, len(message["text"]) * 2))
        self.input.setText(message["text"])
        self.input.setFocus()
        self.show_send_icon(saving=True)
        self.photo_button.hide()
        self.cancel_edit.show()
        self.show_error(None)

    def stop_editing(self):
        if not self.editing:
            return
        self.input.setMaxLength(backend.MAX_MESSAGE_LENGTH)
        self.input.setText(self.draft)
        self.editing = None  # only now, so putting that back doesn't count as typing
        self.show_send_icon()
        self.photo_button.show()
        self.cancel_edit.hide()
        self.show_error(None)

    def confirm_delete(self, message):
        self.ask("Delete message?", "This permanently deletes the message for everyone. This can't be undone.",
                 lambda: self.delete_message(message))

    def delete_message(self, message):
        item = self.contacts.currentItem()
        if not item:
            return
        error = backend.delete_message(message["id"], item.text())
        if not error:
            self.photos.pop(message["id"], None)
            if self.last_file[0] == message["id"]:
                self.last_file = None, None
        if not error and self.editing and self.editing["id"] == message["id"]:
            self.stop_editing()
        self.show_error(error)
        self.refresh()

    def send_message(self):
        text = self.input.text().strip()
        item = self.contacts.currentItem()
        if not (text and item):
            return
        if self.editing:
            error = None
            if text != self.editing["text"]:
                error = backend.edit_message(self.editing["id"], text, item.text(), self.editing["reply_to"])
            if error:
                self.show_error(error)  # what you typed stays in the box
            else:
                self.stop_editing()
                self.refresh()
            return
        error = send_message(text, item.text(), self.replying["id"] if self.replying else None)
        self.show_error(error)
        if not error:  # otherwise what you typed stays in the box
            self.stop_replying()
            self.input.clear()
            self.refresh()
