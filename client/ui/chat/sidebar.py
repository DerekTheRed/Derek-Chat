"""The list on the left: your chats, their previews, and the server's notice."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget

import backend
from backend import ACTIVITY, CHAT_IDS, get_messages, last_seen_label, mark_read, receipt, STATUS, UNREAD
from media import voice
from ui.contacts import (
    BLOCKED, CHAT_ID, ContactDelegate, COUNT, FROM_HOST, GROUP, is_online, MUTED_CHAT, ONLINE, PICTURE,
    PINNED, sort_key, STATE, SUBTITLE,
)
from ui.icons import button_icon
from ui.images import avatar, notice_picture
from ui.pages import NOTICE_PAGE
from ui.style import HEADER
from ui.widgets import line


class SidebarPart:
    """Part of ChatWindow, which has everything that this uses."""

    # Server notices. The host writes one for everyone on the server, and it stays above your chats until they take it down
    def notice_card(self):
        """The row above your chats. A list of one, like the call's."""
        self.notice_row = QListWidget()
        self.notice_row.setItemDelegate(ContactDelegate(self.notice_row))
        self.notice_row.setMouseTracking(True)
        self.notice_row.setFocusPolicy(Qt.NoFocus)
        self.notice_row.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notice_row.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notice_row.setFixedHeight(54)
        self.notice_row.addItem(QListWidgetItem(notice_picture(), "Server notice"))
        self.notice_row.item(0).setData(SUBTITLE, "")
        self.notice_row.item(0).setData(FROM_HOST, True)
        self.notice_row.itemClicked.connect(self.open_notice)
        self.notice_row.hide()
        return self.notice_row

    def notice_page(self):
        """Laid out like a chat: a bar with the name, then just the text."""
        picture, megaphone = QLabel(), QLabel()
        picture.setPixmap(notice_picture().pixmap(QSize(36, 36), self.devicePixelRatioF()))
        megaphone.setPixmap(button_icon("notice", "#ededed").pixmap(QSize(16, 16), self.devicePixelRatioF()))
        header = QHBoxLayout()
        header.setContentsMargins(14, 0, 14, 0)
        header.setSpacing(6)
        header.addWidget(picture)
        header.addSpacing(4)
        header.addWidget(megaphone)
        header.addWidget(QLabel("Server notice", objectName="title"), 1)
        top = QWidget()
        top.setFixedHeight(HEADER)
        top.setLayout(header)
        self.notice_text = QLabel(wordWrap=True, alignment=Qt.AlignTop | Qt.AlignLeft)
        self.notice_text.setTextFormat(Qt.PlainText)  # never as HTML
        self.notice_text.setTextInteractionFlags(Qt.TextSelectableByMouse)  # so it can be copied
        self.notice_text.setContentsMargins(14, 14, 14, 14)
        self.notice_scroll = QScrollArea(widgetResizable=True)
        self.notice_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notice_scroll.setWidget(self.notice_text)
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(top)
        column.addWidget(line())
        column.addWidget(self.notice_scroll, 1)
        QShortcut(QKeySequence(Qt.Key_Escape), page, self.close_page, context=Qt.WidgetWithChildrenShortcut)
        return page

    def open_notice(self):
        self.leave_chat()
        self.open_page(NOTICE_PAGE)  # which runs show_notice()

    def show_notice(self, *_):
        """Keeps the row and the page up to date with what the server says."""
        notice, here = backend.NOTICE, self.area.currentIndex() == NOTICE_PAGE
        if here and not notice:  # it was just taken down. Leaving the page runs this again
            self.close_page()
            return
        self.notice_row.setVisible(bool(notice))
        self.notice_row.setCurrentRow(0 if here else -1)
        if not here:
            self.notice_row.clearSelection()
        if not notice:
            return
        if here:
            if backend.CLIENT["notice_seen"] != notice["id"]:
                backend.set_client_setting("notice_seen", notice["id"])
            if self.notice_text.text() != notice["text"]:  # or it would lose what you've selected
                self.notice_text.setText(notice["text"])
                self.notice_scroll.verticalScrollBar().setValue(0)
        item = self.notice_row.item(0)
        item.setData(SUBTITLE, " ".join(notice["text"].split())[:200])
        item.setData(STATE, "" if backend.CLIENT["notice_seen"] == notice["id"] else "invite")  # blue until you open it

    def check_unread(self):
        """Reports new invites, and chats with new messages except the one you're looking at."""
        invites = {CHAT_IDS[name] for name, status in STATUS.items() if status == "invite" and name in CHAT_IDS}
        known, self.invites_seen = self.invites_seen, invites
        for name, chat_id in list(CHAT_IDS.items()):
            if known is not None and chat_id in invites - known:
                self.on_message(name, chat_id, self.invite_text(name))
        counts = {CHAT_IDS[name]: count for name, count in UNREAD.items() if name in CHAT_IDS}
        before, self.unread_seen = self.unread_seen, counts
        if before is None:  # just opened, so these aren't new
            return
        item = self.contacts.currentItem()
        reading = item.text() if item and self.looking() else None
        for name, chat_id in list(CHAT_IDS.items()):
            new = counts.get(chat_id, 0) - before.get(chat_id, 0)
            call = backend.CALLS.get(name)
            if new == 1 and call and call["ringing"] and voice.AVAILABLE:
                continue  # it's the line saying they started a call, and check_calls() already tells you
            if (new > 0 and name != reading and STATUS[name] == "ready"
                    and backend.muted_until(name) is None):
                text = self.new_text(name, new)
                if text:
                    self.on_message(name, chat_id, text)

    def new_text(self, name, new):
        """What a notification says: their newest messages and reactions, up to three.
        None if there's only something like a call ending."""
        messages = get_messages(name)
        if messages is None:  # couldn't load them
            return "Sent you a message"
        self.save_preview(name, messages)  # so the sidebar doesn't load them again
        new -= sum(self.quiet[CHAT_IDS[name]][-new:])
        if new <= 0:
            return None
        if not backend.CLIENT["message_text"]:
            return "New message" if new == 1 else f"{new} new messages"
        theirs = [(m["at"], 0, i, f"{m['sender']}: {m['text']}" if m["sender"] else m["text"]) for i, m in enumerate(messages)
                  if not m["mine"] and not m["deleted"] and not m["quiet"]]
        theirs += [(when, 1, number, text) for when, number, mine, text
                   in backend.reaction_events(messages) if not mine]
        theirs = [text for *_, text in sorted(theirs)]
        lines = [" ".join(text.split()) for text in theirs[-min(new, 3):]]
        lines = [line if len(line) <= 80 else line[:79] + "…" for line in lines]
        return "\n".join(lines) or "Sent you a message"

    def show_receipt(self, contact, messages):
        """Puts Sent, Delivered or Read by your newest message, and reports what you've read."""
        if self.receipt_label:
            label, time = self.receipt_label
            label.setText(f"{time} · {receipt(contact, messages)}")
        # Only counts as read if the chat is really in front of you
        if self.looking() and messages and STATUS[contact] == "ready":
            mark_read(contact, len(messages),
                      max((r["number"] for m in messages for r in m["reacted"]), default=0))
            if self.unread_seen and not UNREAD.get(contact):
                self.unread_seen[CHAT_IDS[contact]] = 0  # so the very next message still notifies
            self.update_contacts()  # drops the unread badge right away

    def preview_key(self, name):
        """Changes whenever the chat's preview might need loading again."""
        return ACTIVITY[name][0], UNREAD.get(name, 0), backend.CHANGES.get(name, 0)

    def save_preview(self, name, messages):
        """Remembers a chat's newest message as one line for the sidebar."""
        text = "No messages yet"
        newest = next((m for m in reversed(messages) if not m["deleted"]), None)
        if newest:
            text = " ".join(newest["text"].split())  # line breaks don't fit in a row
            if (newest["mine"] or newest["sender"]) and not newest["event"]:
                text = f"{newest['sender'] or 'You'}: {text}"
            reactions = backend.reaction_events(messages)
            if reactions and reactions[-1][0] >= newest["at"]:  # someone reacted after it
                text = " ".join(reactions[-1][3].split())
        self.previews[CHAT_IDS[name]] = self.preview_key(name), text
        # Which of their messages aren't worth a badge or a notification
        self.quiet[CHAT_IDS[name]] = [m["quiet"] for m in messages if not m["mine"] and not m["deleted"]]

    def badge(self, name):
        """How many unread messages to show."""
        unread = UNREAD.get(name, 0)
        return max(unread - sum(self.quiet.get(CHAT_IDS[name], [])[-unread:]), 0) if unread else 0

    def preview(self, name):
        """The newest message. Only loads the chat again when something changed in it."""
        last = ACTIVITY[name][0]
        saved = self.previews.get(CHAT_IDS[name])
        if saved and saved[0] == self.preview_key(name):
            return saved[1]
        if not last:
            return "No messages yet"
        messages = get_messages(name)
        if messages is None:  # couldn't load, so try again on the next refresh
            return saved[1] if saved else last_seen_label(last)
        self.save_preview(name, messages)
        return self.previews[CHAT_IDS[name]][1]

    def update_contacts(self):
        """Keeps the sidebar matching your chats, in order."""
        names = sorted(CHAT_IDS, key=sort_key, reverse=True)
        listed = [self.contacts.item(i).text() for i in range(self.contacts.count())]
        current = self.contacts.currentItem()
        selected = current.text() if current else None
        if current:  # follow the chat, even if their name changed
            selected_id = current.data(CHAT_ID)
            selected = next((n for n in names if CHAT_IDS[n] == selected_id), selected)
        if names != listed:
            self.contacts.blockSignals(True)  # reordering shouldn't reopen the chat
            items = {}
            while self.contacts.count():
                item = self.contacts.takeItem(0)
                items[item.text()] = item
            for name in names:
                self.contacts.addItem(items.get(name) or QListWidgetItem(avatar(name), name))
            self.contacts.setCurrentRow(names.index(selected) if selected in names else -1)
            self.contacts.blockSignals(False)
        for row, name in enumerate(names):
            status = STATUS[name]
            last, _ = ACTIVITY[name]
            if status == "invite":
                subtitle = "Group invite" if name in backend.GROUPS else "Invited you"
            elif status == "waiting":
                subtitle = "Invite sent"
            elif status == "joining":
                subtitle = "Joining…"
            elif status == "ready":
                subtitle = self.preview(name)
            elif status == "old":
                subtitle = backend.OLD_CHAT
            else:  # no key on this device, so the messages can't be read
                subtitle = "Chat key needed"
            self.contacts.item(row).setData(SUBTITLE, subtitle)
            self.contacts.item(row).setData(STATE, status)
            self.contacts.item(row).setData(COUNT, self.badge(name))
            self.contacts.item(row).setData(CHAT_ID, CHAT_IDS[name])
            self.contacts.item(row).setData(ONLINE, is_online(name))
            self.contacts.item(row).setData(GROUP, name in backend.GROUPS)
            self.contacts.item(row).setData(BLOCKED, backend.is_blocked(name))
            self.contacts.item(row).setData(PINNED, backend.pin_place(name) is not None)
            self.contacts.item(row).setData(MUTED_CHAT, backend.muted_until(name) is not None)
            version = backend.picture_version(name)
            if self.contacts.item(row).data(PICTURE) != version:  # they changed it
                self.contacts.item(row).setIcon(avatar(name))
                self.contacts.item(row).setData(PICTURE, version)
        if selected and selected not in names:  # the open chat was removed
            self.contacts.setCurrentRow(-1)
            self.contacts.clearSelection()
            self.open_chat("")

    def show_my_name(self):
        self.my_name.ensurePolished()
        self.my_name.setText(self.my_name.fontMetrics().elidedText(backend.USERNAME, Qt.ElideRight, 186))
        # https is normal, so it's only worth the space when it isn't that
        address = "Address hidden" if backend.CLIENT["hide_address"] else backend.SERVER.removeprefix("https://")
        self.set_elided(self.my_server, address, 186)
