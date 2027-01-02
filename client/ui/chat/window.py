"""The window once you're logged in. Each part of it is in a file of its own next to this one."""
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QScrollArea, QSpacerItem,
    QStackedWidget, QVBoxLayout, QWidget,
)

import backend
from backend import active_label, get_messages, STATUS, sync
from media import voice
from ui.ascii_video import AsciiVideo
from ui.chat.calls import CallsPart
from ui.chat.files import FilesPart
from ui.chat.info import InfoPart
from ui.chat.messages import MessagesPart
from ui.chat.new_chats import NewChatsPart
from ui.chat.reactions import ReactionsPart
from ui.chat.settings import SettingsPart
from ui.chat.sidebar import SidebarPart
from ui.contacts import CHAT_ID, ContactDelegate, SUBTITLE
from ui.icons import button_icon, icon_button
from ui.images import avatar, profile_photo
from ui.live import LiveUpdates
from ui.multimedia import QWebSocket
from ui.pages import (
    ABOUT, ACCOUNT, ACCOUNT_INFO, ACCOUNT_KEY, AUDIO_PAGE, BLOCKED_USERS, CALL_MENU, CHAT, CLIENT, CLIENT_INFO,
    ClientPages, DELETE_ACCOUNT, DEVICES, EMPTY, MEMBERS_PAGE, NEW_CHAT, NEW_GROUP, NOTICE_PAGE, PASSWORD,
    PRIVACY_PAGE, RENAME, SERVER, SETTINGS, UNLOCK,
)
from ui.style import BLUE, ERROR_SECONDS, FOOTER, HEADER, MUTED, PAGE_WIDTH, RED, SIDEBAR
from ui.text import MessageInput
from ui.viewer import MediaViewer
from ui.widgets import card, CheckBox, line, note, push, side_by_side, square_button
from ui.workers import WORKERS


class ChatWindow(SidebarPart, MessagesPart, FilesPart, ReactionsPart, CallsPart, NewChatsPart, InfoPart, SettingsPart, ClientPages, QWidget):
    def __init__(self, on_logout, on_message, on_quit):
        super().__init__()
        self.on_logout = on_logout
        self.on_quit = on_quit
        self.on_message = on_message  # called with (name, chat ID, text) for new messages
        self.invites_seen = None  # chat IDs of invites at the last check
        self.unread_seen = None  # chat ID -> unread count at the last check
        self.editing = None  # the message being edited
        self.replying = None  # the message being replied to
        self.draft = ""  # what was in the text box before editing
        self.bubbles = []  # (bubble, time label) for each message on screen, oldest first
        self.jobs = []  # (background task, what to do with its result)
        self.job_timer = QTimer(self)
        self.job_timer.timeout.connect(self.check_jobs)
        self.photos = {}  # message ID -> decrypted photo. Only in memory, never saved
        self.last_file = None, None  # (message ID, data) of the newest file opened
        self.file_states = {}  # message ID -> what its bubble says while loading
        self.sending = None  # name of the file being sent
        self.preparing = False  # True while one is being read
        self.to_send = []  # files waiting for you to confirm them, see offer_files()
        self.progress = 0
        self.loading = set()  # message IDs being downloaded
        self.viewer = MediaViewer(self)
        self.viewer.closed.connect(self.viewer_closed)
        self.viewer.screen_left.connect(self.stop_watching)
        self.viewer.screen_volume.connect(lambda volume: self.watching and self.watching[1].set_volume(volume))
        self.viewer.step.connect(self.step_media)
        self.viewer.copy.connect(self.copy_media)
        self.viewer.save.connect(self.save_media)
        self.on_confirm = None  # what the "are you sure" card will do
        self.on_cancel = None  # and what happens if you don't
        self.shade = self.confirm_box()
        self.reacting = None  # ID of the message you're choosing an emoji for
        self.picker = self.emoji_picker()
        self.faces = {}  # user ID -> (picture version, picture to put by their messages)
        self.faces_drawn = None  # which pictures the open chat was drawn with
        self.previews = {}  # chat ID -> (activity it was made from, newest message)
        self.quiet = {}  # chat ID -> for each of their messages, whether it's only something like a call ending
        # Sidebar
        sidebar = QFrame(objectName="sidebar")
        sidebar.setFixedWidth(SIDEBAR)
        left = QVBoxLayout(sidebar)
        left.setContentsMargins(0, 0, 0, 0)  # no side gap, so the highlight spans the sidebar
        left.setSpacing(0)
        self.contacts = QListWidget()
        self.contacts.setItemDelegate(ContactDelegate(self.contacts))
        self.contacts.setMouseTracking(True)  # for the hover color
        self.update_contacts()
        plus = icon_button("plus", "New chat")
        plus.clicked.connect(self.open_new_chat)
        settings = icon_button("gear", "Settings")
        settings.clicked.connect(self.open_settings)
        self.my_photo = QPushButton(objectName="photo")
        self.my_photo.setFixedSize(36, 36)
        self.my_photo.setIconSize(QSize(36, 36))
        self.my_photo.setIcon(avatar(backend.USERNAME))
        self.my_photo.setCursor(Qt.PointingHandCursor)
        self.my_photo.clicked.connect(self.open_my_photo)
        who = QVBoxLayout()
        who.setSpacing(2)
        self.my_name = QLabel(objectName="me")
        self.my_server = QLabel(objectName="muted")
        self.my_server.setTextFormat(Qt.PlainText)
        self.my_name.setTextFormat(Qt.PlainText)
        self.show_my_name()
        who.addStretch()
        who.addWidget(self.my_name)
        who.addWidget(self.my_server)
        who.addStretch()
        profile = QHBoxLayout()
        profile.setContentsMargins(12, 0, 12, 0)
        profile.setSpacing(10)
        profile.addWidget(self.my_photo)
        profile.addLayout(who, 1)
        top = QWidget()
        top.setFixedHeight(HEADER)
        top.setLayout(profile)
        left.addWidget(top)
        left.addWidget(line())
        left.addWidget(self.notice_card())
        left.addWidget(self.call_card())
        left.addWidget(self.contacts)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(12, 0, 12, 0)
        buttons.setSpacing(4)
        buttons.addWidget(settings)
        buttons.addWidget(plus)
        buttons.addStretch()
        footer = QWidget()
        footer.setFixedHeight(FOOTER)
        footer.setLayout(buttons)
        left.addWidget(line())
        left.addWidget(footer)

        # Chat area
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.name = QLabel(objectName="title")
        self.name.setTextFormat(Qt.PlainText)  # group names can be anything
        self.scroll = QScrollArea(widgetResizable=True)
        bar = self.scroll.verticalScrollBar()
        self.first = 0  # index of the oldest message on screen
        self.shown = None
        self.building = False  # True while the message page is being replaced
        self.scroll_mode = "bottom"  # what to do when the page grows: bottom, older or stay
        self.old_bottom = 0
        bar.rangeChanged.connect(self.page_grew)
        bar.valueChanged.connect(self.scrolled)
        self.input = MessageInput("Write a message")
        self.input.setMaxLength(backend.MAX_MESSAGE_LENGTH)
        self.input.returnPressed.connect(self.send_message)
        self.input.resized.connect(self.input_resized)
        self.input.pasted.connect(self.offer_files)
        self.input.textChanged.connect(self.typed)

        self.photo = QPushButton(objectName="photo")
        self.photo.setFixedSize(36, 36)
        self.photo.setIconSize(QSize(36, 36))
        self.photo.setCursor(Qt.PointingHandCursor)
        self.photo.clicked.connect(self.open_profile_photo)
        header = QHBoxLayout()
        header.setContentsMargins(14, 0, 14, 0)
        header.setSpacing(10)
        header.addWidget(self.photo)
        self.active = QLabel(objectName="muted")
        self.active.setTextFormat(Qt.PlainText)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        titles.addStretch()  # keeps the name centered when there's nothing under it
        self.group_icon = QLabel()
        self.group_icon.setPixmap(button_icon("people", "#ededed").pixmap(QSize(16, 16), self.devicePixelRatioF()))
        self.group_icon.hide()
        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        name_row.addWidget(self.group_icon)
        name_row.addWidget(self.name, 1)
        titles.addLayout(name_row)
        titles.addWidget(self.active)
        titles.addStretch()
        header.addLayout(titles, 1)
        self.call_button = icon_button("phone", "Call")
        self.call_button.clicked.connect(self.start_call)
        header.addWidget(self.call_button)
        info = icon_button("dots", "Chat info")
        info.clicked.connect(self.open_info)
        header.addWidget(info)
        top = QWidget()
        top.setFixedHeight(HEADER)
        top.setLayout(header)
        right.addWidget(top)
        right.addWidget(line())
        right.addWidget(self.scroll)
        # A strip for replies, above the bar
        self.reply_text = QLabel(objectName="muted")
        self.reply_text.setTextFormat(Qt.PlainText)
        no_reply = icon_button("close", "Cancel reply")
        no_reply.clicked.connect(self.stop_replying)
        reply = QFrame(objectName="reply")
        reply_row = QHBoxLayout(reply)
        reply_row.setContentsMargins(12, 2, 4, 2)
        reply_row.addWidget(self.reply_text, 1)
        reply_row.addWidget(no_reply)
        self.reply_bar = QWidget()
        reply_space = QVBoxLayout(self.reply_bar)
        reply_space.setContentsMargins(12, 4, 12, 8)
        reply_space.addWidget(reply)
        self.reply_bar.hide()
        right.addWidget(self.reply_bar)
        right.addWidget(line())

        # Shown instead of the message box while an invite is pending
        self.notice = QLabel(objectName="muted")
        self.notice.setTextFormat(Qt.PlainText)
        self.accept_button = push("Accept", self.accept_invite, "send")
        self.decline_button = push("Decline", self.decline_invite)
        # And if this device doesn't have the key
        self.key_box = QLineEdit(placeholderText="Chat key or account key")
        self.key_box.returnPressed.connect(self.submit_key)
        self.decrypt_button = square_button("unlock", "Decrypt", self.submit_key)
        self.photo_button = icon_button("clip", "Send a photo or file")
        self.photo_button.clicked.connect(self.choose_file)
        self.send_button = square_button("send", "Send", self.send_message)
        self.cancel_edit = push("Cancel", self.stop_editing)
        self.cancel_edit.hide()
        QShortcut(QKeySequence(Qt.Key_Escape), self.input, self.stop_composing,
                  context=Qt.WidgetShortcut)
        self.bar = QWidget()
        self.bar.setFixedHeight(FOOTER)  # the same as the one under the chats, see fit_bar()
        bottom = QHBoxLayout(self.bar)
        bottom.setContentsMargins(12, 10, 12, 10)
        bottom.setSpacing(8)
        clip = QVBoxLayout()  # keeps it level with the last line
        clip.setContentsMargins(0, 0, 0, 3)
        clip.addStretch()
        clip.addWidget(self.photo_button)
        bottom.addWidget(self.notice, 1)
        bottom.addWidget(self.accept_button)
        bottom.addWidget(self.decline_button)
        bottom.addLayout(clip)
        bottom.addWidget(self.input, 1)
        bottom.addWidget(self.key_box, 1)
        bottom.addWidget(self.decrypt_button)
        bottom.addWidget(self.send_button, 0, Qt.AlignBottom)
        bottom.addWidget(self.cancel_edit, 0, Qt.AlignBottom)
        right.addWidget(self.bar)

        chat_page = QWidget()
        chat_page.setLayout(right)
        self.action_error = note()  # floats over the messages, see show_error()
        self.action_error.setParent(chat_page)
        self.action_error.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.action_error.hide()
        self.error_timer = QTimer(self)
        self.error_timer.setSingleShot(True)
        self.error_timer.timeout.connect(self.action_error.hide)
        self.area = QStackedWidget()
        self.area.addWidget(self.start_page())
        self.area.addWidget(chat_page)
        self.area.addWidget(self.new_chat_page())
        self.area.addWidget(self.settings_page())
        self.area.addWidget(self.info_page())
        self.area.addWidget(self.rename_page())
        self.area.addWidget(self.password_page())
        self.area.addWidget(self.show_key_page())
        self.area.addWidget(self.delete_account_page())
        self.area.addWidget(self.devices_page())
        self.area.addWidget(self.new_group_page())
        self.area.addWidget(self.members_page())
        self.area.addWidget(self.mute_page())
        self.area.addWidget(self.account_page())
        self.area.addWidget(self.client_page(self.open_settings, self.open_audio))
        self.area.addWidget(self.server_page())
        self.area.addWidget(self.account_info_page())
        self.key_page_button = push("Show account key", self.ask_account_key, "danger")
        self.enter_key_button = push("Enter account key", self.open_unlock)
        self.key_status = note()
        self.make_key_button = push("Generate key", self.generate_key, "send")
        self.area.addWidget(self.client_info_page(self.open_settings, [
            self.key_page_button, side_by_side(self.enter_key_button, self.make_key_button)], names=["Account key", "Call quality"], status=self.key_status))
        self.area.addWidget(self.account_key_page())
        self.area.addWidget(self.unlock_page())
        self.area.addWidget(self.call_page())
        self.area.addWidget(self.blocked_page())
        self.area.addWidget(self.privacy_page())
        self.area.addWidget(self.audio_page(self.open_client))
        self.area.addWidget(self.call_menu())
        self.area.addWidget(self.notice_page())
        self.area.addWidget(self.about_page(self.open_settings))
        self.audio_settings.changed.connect(self.change_audio)
        self.area.currentChanged.connect(self.call_page_shown)
        self.area.currentChanged.connect(self.forget_key)
        self.area.currentChanged.connect(self.show_notice)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(sidebar)
        root.addWidget(line(vertical=True))
        root.addWidget(self.area, 1)

        self.contacts.setFocusPolicy(Qt.NoFocus)
        self.contacts.currentTextChanged.connect(self.open_chat)
        self.contacts.itemClicked.connect(self.close_page)
        self.show_start_hint()
        self.show_notice()
        self.check_unread()  # what's already there isn't new
        if backend.VAULT_STATE == "locked" and "nokey" in STATUS.values():
            self.open_unlock()

        self.timer = QTimer(self)  # check the server for new messages
        self.timer.timeout.connect(self.refresh)
        self.timer.start(3000)
        self.soon = QTimer(self)  # so several changes at once only take one look
        self.soon.setSingleShot(True)
        self.soon.setInterval(20)
        self.soon.timeout.connect(self.refresh_soon)
        self.typing_timer = QTimer(self)  # for people whose app stops saying that they're typing
        self.typing_timer.timeout.connect(self.show_typing)
        self.live = LiveUpdates(self) if QWebSocket else None
        if self.live:
            self.live.changed.connect(self.soon.start)
            self.live.typing.connect(self.show_typing)
            # It still looks now and then, for things like who's online
            self.live.connected.connect(lambda on: self.timer.setInterval(10000 if on else 3000))

    def start_page(self):
        """What's on the right until you open a chat."""
        video = AsciiVideo()
        self.start_hint = note()
        page = QWidget()
        form = QVBoxLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(0)
        if video.frames:
            form.addWidget(video, 1)
            self.start_hint.setContentsMargins(0, 0, 0, 24)
            form.addWidget(self.start_hint)
        else:
            form.addWidget(self.start_hint, alignment=Qt.AlignCenter)
        return page

    def show_start_hint(self):
        self.start_hint.setText("" if self.contacts.count() else "No chats yet. Select + to invite someone.")
        self.start_hint.setVisible(not self.contacts.count())

    def open_chat(self, contact):
        self.tell_typing(None)
        self.to_send.clear()
        self.close_confirm()
        self.viewer.finish()
        self.close_picker()
        self.stop_replying()
        self.stop_editing()
        # Background updates shouldn't pull you away from new chat or settings
        if self.area.currentIndex() not in (NEW_CHAT, SETTINGS, RENAME, PASSWORD, DELETE_ACCOUNT, DEVICES,
                                            NEW_GROUP, ACCOUNT, CLIENT, SERVER, ACCOUNT_INFO, CLIENT_INFO,
                                            ACCOUNT_KEY, UNLOCK, BLOCKED_USERS, PRIVACY_PAGE, AUDIO_PAGE, CALL_MENU, NOTICE_PAGE, ABOUT):
            self.area.setCurrentIndex(CHAT if contact else EMPTY)
        if not contact:  # the open chat was removed
            return
        self.show_error(None)
        self.name.setText(contact)
        self.photo.setIcon(avatar(contact))
        self.key_box.clear()
        self.shown = None
        self.show_messages([])  # clear the previous chat
        self.refresh()
        self.input.setFocus()

    def refresh(self):
        # sync() picks up new invites and accepted ones
        if sync() == "Not logged in" and hasattr(self, "timer"):
            self.on_logout()  # the session expired
            return
        if backend.CAN_WATCH and getattr(self, "live", None):
            self.live.start()
        self.check_unread()
        self.check_calls()
        if not self.editing and hasattr(self, "timer") and self.input.maxLength() != backend.MAX_MESSAGE_LENGTH:
            self.input.setMaxLength(backend.MAX_MESSAGE_LENGTH)  # the server changed it
        self.update_contacts()
        if hasattr(self, "my_photo"):
            self.show_my_name()
            self.my_photo.setIcon(avatar(backend.USERNAME))
            if hasattr(self, "privacy_boxes"):
                self.show_privacy()  # in case another device changed it
        self.show_start_hint()
        self.show_notice()
        item = self.contacts.currentItem()
        if item:
            self.update_state(item.text())
            if self.area.currentIndex() == MEMBERS_PAGE:
                self.fill_members(item.text())
            faces = [person.get("avatar") and backend.person_picture(person["id"])[0]
                     for person in backend.GROUPS.get(item.text(), {}).get("people", [])]
            messages = get_messages(item.text())
            visible = [m for m in messages or [] if not m["deleted"]]
            visible += backend.typing_messages(item.text(), visible)
            if messages is not None and visible != self.shown:
                self.show_messages(visible)
                self.check_viewer()
            elif self.shown and faces != self.faces_drawn:  # someone's picture just arrived or changed
                self.group_times()
            self.faces_drawn = faces
            if messages is not None:
                if STATUS[item.text()] == "ready":
                    self.save_preview(item.text(), messages)
                    item.setData(SUBTITLE, self.preview(item.text()))
                self.show_receipt(item.text(), messages)

    def looking(self):
        """True if the open chat is really in front of you."""
        return self.area.currentIndex() == CHAT and self.window().isActiveWindow()

    def refresh_soon(self):
        if self.timer.isActive():  # not if you've logged out since
            self.refresh()

    def show_chat(self, chat_id):
        """Opens a chat from outside, like from a notification."""
        if self.incoming and self.call["chat_id"] == chat_id:  # it was about their call
            self.open_call()
            return
        for row in range(self.contacts.count()):
            if self.contacts.item(row).data(CHAT_ID) == chat_id:
                self.contacts.setCurrentRow(row)
                self.close_page()

    def fit_bar(self):
        """Makes room for the message box when it has more than one line."""
        extra = 0 if self.input.isHidden() else self.input.height() - self.input.HEIGHT
        self.bar.setFixedHeight(FOOTER + extra)

    def input_resized(self):
        messages = self.scroll.verticalScrollBar()
        # Keeps the newest message in view, unless you've scrolled up
        self.scroll_mode = "bottom" if messages.value() >= messages.maximum() - 2 else "stay"
        self.fit_bar()

    def update_state(self, contact):
        """Shows what you can do in this chat right now."""
        self.name.setText(contact)
        self.group_icon.setVisible(contact in backend.GROUPS)
        label = active_label(contact)
        call = backend.CALLS.get(contact)
        if call and not self.voice:
            label = f"{len(call['people'])} in a call. Select the phone to join." if call["people"] else label
        self.call_button.setIcon(button_icon("phone", BLUE if call else "#d4d4d4"))
        problem = backend.warning(contact)
        if not problem and backend.verification(contact) == "verified":
            label = f"Verified · {label}" if label else "Verified"
        self.active.setText(problem or label)
        self.active.setStyleSheet(f"color: {RED};" if problem else "")
        self.active.setVisible(bool(problem or label))
        status = STATUS[contact]
        ready = status == "ready"
        self.input.setVisible(ready)
        self.send_button.setVisible(ready)
        self.photo_button.setVisible(ready and self.editing is None)
        self.call_button.setVisible(
            ready and voice.AVAILABLE and backend.CAN_CALL)
        self.cancel_edit.setVisible(ready and self.editing is not None)
        self.reply_bar.setVisible(ready and self.replying is not None)
        locked = status == "nokey"
        self.notice.setVisible(not ready and not locked)
        self.key_box.setVisible(locked)
        self.decrypt_button.setVisible(locked)
        self.fit_bar()
        self.notice.setText({
            "invite": self.invite_text(contact),
            "joining": "You'll be let in once someone in the group is online",
            "waiting": f"Waiting for {contact} to accept",
            "old": backend.OLD_CHAT,
        }.get(status, ""))
        self.accept_button.setVisible(status == "invite")
        self.decline_button.setVisible(status in ("invite", "waiting", "joining"))
        self.decline_button.setText({"invite": "Decline", "joining": "Leave"}.get(status, "Cancel"))
        self.fill_info(contact)
        self.photo.setIcon(avatar(contact))
        has_photo = not profile_photo(contact).isNull()  # nothing to zoom in on otherwise
        self.photo.setCursor(Qt.PointingHandCursor if has_photo else Qt.ArrowCursor)

    def invite_text(self, contact):
        group = backend.GROUPS.get(contact)
        if not group:
            return f"{contact} invited you to chat"
        owner = next((p["name"] for p in group["people"] if p["id"] == group["owner"]), "Someone")
        return f"{owner} invited you to a group"

    def show_error(self, error, working=False):
        """Shows a problem just above the message box for a few seconds.
        If working is True, it's what's happening instead, and stays until it's replaced."""
        self.error_timer.stop()
        if not error:
            self.action_error.hide()
            return
        self.action_error.setStyleSheet(f"color: {MUTED if working else RED}; background: transparent;")
        self.action_error.setText(error)
        messages = self.scroll.geometry()
        width = messages.width() - 24
        self.action_error.ensurePolished()  # so it measures with the right font
        height = self.action_error.heightForWidth(width)
        self.action_error.setGeometry(messages.x() + 12, messages.bottom() - height - 5, width, height)
        self.action_error.show()
        self.action_error.raise_()
        if not working:
            self.error_timer.start(ERROR_SECONDS * 1000)

    def leave_chat(self):
        """Deselects the open chat, so going back from a page leads to the animation."""
        self.contacts.setCurrentRow(-1)
        self.contacts.clearSelection()

    def close_page(self):
        self.area.setCurrentIndex(CHAT if self.contacts.currentItem() else EMPTY)

    def run_job(self, done, work, *args):
        """Runs work(*args) in the background, then done(future) back in the window."""
        self.jobs.append((WORKERS.submit(work, *args), done))
        self.job_timer.start(50)

    def check_jobs(self):
        if self.sending:
            percent = f" {self.progress:.0%}" if 0 < self.progress < 1 else ""
            self.show_error(f"Sending {self.sending}…{percent}", working=True)
        finished = [job for job in self.jobs if job[0].done()]
        self.jobs = [job for job in self.jobs if job not in finished]
        if not self.jobs:
            self.job_timer.stop()
        for future, done in finished:
            done(future)

    def confirm_box(self):
        """The "are you sure" card, drawn over the whole window."""
        shade = QFrame(self, objectName="shade")
        card = QFrame(objectName="card")
        card.setFixedWidth(PAGE_WIDTH)
        self.confirm_title = QLabel(objectName="title", alignment=Qt.AlignHCenter)
        self.confirm_title.setTextFormat(Qt.PlainText)
        self.confirm_text = note()
        self.confirm_option = CheckBox("")
        self.confirm_option.setCursor(Qt.PointingHandCursor)
        self.confirm_button = push("Delete", self.confirmed, "danger")
        self.confirm_button.setAutoDefault(True)  # so Enter presses it, if it's selected
        self.keep_button = push("Cancel", self.close_confirm)
        form = QVBoxLayout(card)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(8)
        form.addWidget(self.confirm_title)
        form.addWidget(self.confirm_text)
        form.addSpacing(8)
        form.addWidget(self.confirm_option, alignment=Qt.AlignHCenter)
        self.confirm_gap = QSpacerItem(0, 0)  # under the check box, when there is one. As much as above it
        form.addItem(self.confirm_gap)
        self.confirm_form = form
        form.addLayout(side_by_side(self.keep_button, self.confirm_button))
        QVBoxLayout(shade).addWidget(card, alignment=Qt.AlignCenter)
        QShortcut(QKeySequence(Qt.Key_Escape), shade, self.close_confirm,
                  context=Qt.WidgetWithChildrenShortcut)
        shade.hide()
        return shade

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.shade.setGeometry(self.rect())

    def ask(self, title, text, action, button="Delete", kind="danger", option=None, cancel=None):
        """Shows the "are you sure" card. action runs only if you press its button, and cancel if you don't.
        option is (text, if it's on, if you can change it) for a check box, which is self.confirm_option."""
        self.confirm_button.setText(button)
        self.confirm_button.setObjectName(kind)
        self.confirm_button.style().unpolish(self.confirm_button)  # so it gets its new colors
        self.confirm_button.style().polish(self.confirm_button)
        self.on_confirm, self.on_cancel = action, cancel
        self.confirm_option.setVisible(bool(option))
        self.confirm_gap.changeSize(0, 8 if option else 0)
        self.confirm_form.invalidate()
        if option:
            self.confirm_option.setText(option[0])
            self.confirm_option.setChecked(option[1])
            self.confirm_option.setEnabled(option[2])
        self.confirm_title.setText(title)
        self.confirm_text.setText(text)
        self.shade.setGeometry(self.rect())
        self.shade.show()
        self.shade.raise_()
        # A stray key press can't delete anything, but Enter can send
        (self.keep_button if kind == "danger" else self.confirm_button).setFocus()

    def close_confirm(self):
        if self.on_confirm:
            cancel, self.on_confirm, self.on_cancel = self.on_cancel, None, None
            self.shade.hide()
            page = self.area.currentWidget()
            (self.input if self.area.currentIndex() == CHAT else page).setFocus()
            if cancel:
                cancel()

    def confirmed(self):
        action, self.on_cancel = self.on_confirm, None
        self.close_confirm()
        if action:
            action()
