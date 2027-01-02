"""Settings, and everything about your account."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget

import backend
from backend import change_password, change_username, CHAT_IDS
from media import opus, voice
from ui.images import avatar, encode_image, qr_picture
from ui.pages import (
    ABOUT, ACCOUNT, ACCOUNT_INFO, ACCOUNT_KEY, AUDIO_PAGE, BLOCKED_USERS, CLIENT, CLIENT_INFO, DELETE_ACCOUNT,
    DEVICES, PASSWORD, PRIVACY_PAGE, RENAME, SERVER, SETTINGS, UNLOCK,
)
from ui.widgets import build_page, card, CheckBox, hint, info_card, note, push
from utils.file_kinds import file_size
from utils.metadata import strip_metadata


class SettingsPart:
    """Part of ChatWindow, which has everything that this uses."""

    def settings_page(self):
        return build_page("Settings", [
            [push("Account settings", self.open_account),
             push("Client settings", self.open_client)],
            [push("Account info", self.open_account_info),
             push("Client info", self.open_client_info),
             push("Server info", self.open_server_info)],
            [push("About", lambda: self.open_page(ABOUT))],
            [push("Quit", self.on_quit), push("Log out", self.on_logout, "danger")],
        ], self.close_page)

    def open_client(self):
        self.show_client_settings()
        self.open_page(CLIENT)

    def open_audio(self):
        self.audio_settings.load()
        self.open_page(AUDIO_PAGE)

    def open_client_info(self):
        self.key_status.clear()
        state = backend.VAULT_STATE
        self.client_values["Account key"].setText({
            "ready": "Saved here", "locked": "Not on this device", "missing": "None yet"}.get(state, "Unknown"))
        self.client_values["Call quality"].setText(
            "Not supported" if not voice.AVAILABLE else "High (Opus)" if opus.load() else "Basic (no Opus)")
        self.key_page_button.setVisible(state == "ready")
        self.enter_key_button.setVisible(state in ("locked", "missing"))
        self.make_key_button.setVisible(state in ("locked", "missing"))
        self.open_page(CLIENT_INFO)

    def account_page(self):
        """Settings that are the same on all your devices."""
        self.settings_status = note()
        return build_page("Account settings", [
            [push("Change profile photo", self.choose_my_photo),
             push("Change username", lambda: self.open_form(RENAME)),
             push("Change password", lambda: self.open_form(PASSWORD))],
            [push("Privacy", self.open_privacy),
             push("Devices", self.open_devices)],
            [push("Delete account", lambda: self.open_form(DELETE_ACCOUNT), "danger")],
        ], self.open_settings, self.settings_status)

    def privacy_page(self):
        self.privacy_boxes = self.switches({
            "read_receipts": "Send read receipts", "show_online": "Show online status",
            "allow_invites": "Let people invite me to chats"}, self.change_privacy)
        self.show_privacy()
        self.privacy_status = note()
        return build_page("Privacy", [
            [card(self.privacy_boxes["read_receipts"], self.privacy_boxes["show_online"],
                  hint("These work both ways. If you turn off read receipts, you won't see when other people have "
                       "read your messages. If you hide your online status, you won't see when anyone else is online "
                       "or typing, and they won't see when you are."))],
            [card(self.privacy_boxes["allow_invites"],
                  hint("If this is off, nobody can invite you to a chat or group. You can still invite other people."))],
        ], self.open_account, self.privacy_status)

    def open_privacy(self):
        self.show_privacy()
        self.privacy_status.clear()
        self.open_page(PRIVACY_PAGE)

    def account_info_page(self):
        frame, self.account_values = info_card(("Username", "User ID", "Chats", "Groups", "Devices", "Blocked users"))
        self.blocked_button = push("Blocked users", self.open_blocked)
        return build_page("Account info", [[frame], [self.blocked_button]], self.open_settings, width=410)  # fits a user ID

    def blocked_page(self):
        """Everyone you've blocked, with a way to unblock each one."""
        rows = QWidget()
        holder = QVBoxLayout(rows)
        holder.setContentsMargins(0, 0, 0, 0)
        self.blocked_rows = QVBoxLayout()
        self.blocked_rows.setSpacing(8)
        holder.addLayout(self.blocked_rows)
        holder.addStretch()
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedHeight(260)
        scroll.setWidget(rows)
        self.blocked_note, self.blocked_error = note(), note(kind="error")
        return build_page("Blocked users", [[self.blocked_note], [scroll]], self.open_account_info, self.blocked_error)

    def open_blocked(self):
        self.show_blocked()
        self.open_page(BLOCKED_USERS)

    def show_blocked(self, error=None):
        while self.blocked_rows.count():
            old = self.blocked_rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        blocked = backend.BLOCKED
        self.blocked_note.setText("These people can't message, call or invite you." if blocked else
                                  "You haven't blocked anyone.")
        self.blocked_error.setText(error or "")
        for user_id, username in sorted(blocked.items(), key=lambda user: user[1].lower()):
            row = QFrame(objectName="device")
            line_up = QHBoxLayout(row)
            line_up.setContentsMargins(12, 10, 10, 10)
            name = QLabel(username, objectName="title")
            name.setTextFormat(Qt.PlainText)
            line_up.addWidget(name, 1)
            line_up.addWidget(push("Unblock", lambda user_id=user_id: self.unblock(user_id)))
            self.blocked_rows.addWidget(row)

    def unblock(self, user_id):
        error = backend.set_blocked(user_id, False)
        self.update_contacts()
        self.show_blocked(error)

    def open_account_info(self):
        devices, _ = backend.get_devices()
        for name, value in {
            "Username": backend.USERNAME,
            "User ID": backend.MY_ID,
            "Chats": len(CHAT_IDS) - len(backend.GROUPS),
            "Groups": len(backend.GROUPS),
            "Devices": "Unknown" if devices is None else len(devices),
            "Blocked users": len(backend.BLOCKED),
        }.items():
            self.account_values[name].setText(str(value))
        self.open_page(ACCOUNT_INFO)

    def account_key_page(self):
        """The one key that unlocks every chat on another device."""
        self.account_picture = QLabel(alignment=Qt.AlignHCenter)
        self.account_text = QLabel(objectName="safety", alignment=Qt.AlignHCenter)
        self.account_text.setTextFormat(Qt.PlainText)
        self.account_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return build_page("Account key", [
            [note("Enter this on a new device to unlock all your chats there. Keep a copy "
                  "somewhere safe, in case you lose this device.")],
            [self.account_picture, self.account_text],
            [push("Reset account key", self.confirm_new_key, "danger")],
        ], self.open_client_info)

    def ask_account_key(self):
        self.ask("Show account key?", "This key unlocks all of your chats. Anyone who gets it and can log in "
                 "to your account could read everything. Never share it, and make sure nobody can see "
                 "your screen.", self.open_account_key, "Show key")

    def open_account_key(self):
        key = backend.account_key()
        if key is None:
            return
        self.account_picture.setPixmap(qr_picture(key))
        self.account_text.setText(f"{key[:22]}\n{key[22:]}")  # two lines, so it fits
        self.open_page(ACCOUNT_KEY)

    def unlock_page(self):
        """For a device that doesn't have the account key yet."""
        self.unlock_input = QLineEdit(placeholderText="Account key")
        self.unlock_input.returnPressed.connect(self.unlock)
        self.unlock_error = note(kind="error")
        return build_page("Unlock your chats", [
            [note("Enter your account key to open your chats on this device. To find it, use a device "
                  "that has it and go to Settings, Client info, then Show account key.")],
            [self.unlock_input, push("Unlock", self.unlock, "send")],
            [push("Generate a new key instead", self.generate_key)],
        ], self.close_page, self.unlock_error)

    def open_unlock(self):
        self.unlock_error.clear()
        self.area.setCurrentIndex(UNLOCK)
        self.unlock_input.setFocus()

    def unlock(self):
        if not self.unlock_input.text().strip():
            return
        error = backend.unlock_account(self.unlock_input.text())
        self.unlock_error.setText(error or "")
        if not error:
            self.close_page()
            self.refresh()  # shows everything it unlocked

    def generate_key(self):
        """For a device without the account key."""
        if backend.VAULT_STATE != "missing":
            self.confirm_new_key()  # there's one already, so this would replace it
            return
        error = backend.new_account_key()
        if error:
            self.open_unlock()
            self.unlock_error.setText(error)
        else:
            self.key_made("New account key generated")

    def key_made(self, text):
        """Says so where the key can be shown, instead of showing it when someone might be looking."""
        self.open_client_info()
        self.key_status.setText(text)

    def confirm_new_key(self):
        """For when the key is lost, or someone else might have it."""
        had_one = backend.account_key() is not None

        def start_over():
            error = backend.new_account_key()
            if not error:
                self.key_made("Account key reset. Your other devices will need the new one." if had_one
                              else "New account key generated")
            elif had_one:
                self.open_client_info()
                self.ask("Couldn't reset your account key", f"{error.rstrip('.')}. Your account key hasn't changed.",
                         start_over, "Try again")
            else:
                self.open_unlock()
                self.unlock_error.setText(error)

        if had_one:
            text = ("The old key will stop working, and your other devices will need the new one. This doesn't "
                    "change the keys of the chats themselves, so if someone already opened them with the old "
                    "key, delete those chats and start new ones.")
        else:
            text = ("This replaces your account's current key, so your other devices will need the new one. Chats "
                    "that are locked on this device stay locked, unless you enter their keys one by one.")
        self.ask("Reset account key?" if had_one else "Generate a new key?", text, start_over,
                 "Reset key" if had_one else "Generate")

    def server_page(self):
        """What this server is and what it allows."""
        frame, self.server_values = info_card(
            ("Address", "Server version", "Connection", "Message limit", "File size limit", "File storage time", "Group size limit",
             "Speakers per call", "Streams per call", "Stream bitrate", "Stream frame rate"))
        self.server_values["Address"].setWordWrap(True)  # some are too long for one line
        return build_page("Server info", [[frame]], self.open_settings)

    def open_server_info(self):
        days = backend.FILE_DAYS

        def limit(name, text):
            return text.format(backend.LIMITS.get(name, "Unknown"))

        for name, value in {
            "Address": backend.SERVER,
            "Server version": backend.SERVER_VERSION,
            "Connection": "Encrypted (HTTPS)" if backend.SERVER.startswith("https://") else "Not encrypted (HTTP)",
            "Message limit": f"{backend.MAX_MESSAGE_LENGTH:,} characters",
            "File size limit": file_size(backend.MAX_FILE_BYTES),
            "File storage time": f"{days} day{'' if days == 1 else 's'}" if days else "Forever",
            "Group size limit": limit("group_members", "{} people"),
            "Speakers per call": limit("speakers", "{} at once"),
            "Streams per call": limit("streams", "{} at once"),
            "Stream bitrate": limit("stream_megabits", "Up to {} Mbps"),
            "Stream frame rate": limit("stream_fps", "Up to {} FPS"),
        }.items():
            self.server_values[name].setText(value)
        self.open_page(SERVER)

    def form_page(self, title, placeholders, action, submit, warning=None, done=None):
        """A page of text boxes. submit() gets what was typed and returns an error or None.
        A warning makes the button red. done() replaces going back to settings afterwards."""
        fields = [QLineEdit(placeholderText=placeholder) for placeholder in placeholders]
        secret = [field for field in fields if "password" in field.placeholderText().lower()]
        show = CheckBox("Show password" if len(secret) == 1 else "Show passwords")
        show.setCursor(Qt.PointingHandCursor)
        error_label = note(kind="error")

        def show_passwords(visible):
            for field in secret:
                field.setEchoMode(QLineEdit.Normal if visible else QLineEdit.Password)

        def run():
            error = submit(*[field.text() for field in fields])
            error_label.setText(error or "")
            if not error and done:
                done()
            elif not error:
                self.open_account()
                self.show_settings_status(f"{title[7:].capitalize()} updated")

        show_passwords(False)
        show.toggled.connect(show_passwords)
        for field in fields:
            field.returnPressed.connect(run)
        page = build_page(title, [
            *([[note(warning)]] if warning else []),
            [*fields, show],
            [push(action, run, "danger" if warning else "send")],
        ], self.open_account, error_label)
        page.fields, page.error_label, page.show_box = fields, error_label, show
        return page

    def rename_page(self):
        def submit(name, password):
            name = name.strip()
            if not (name and password):
                return "Enter a new username and your current password"
            error = change_username(name, password)
            if not error:
                self.show_my_name()
                self.my_photo.setIcon(avatar(name))
            return error

        return self.form_page("Change username", ["New username", "Current password"],
                              "Save username", submit)

    def password_page(self):
        def submit(current, new, confirm):
            if not current:
                return "Enter your current password"
            if len(new) < 8:
                return "Passwords must be at least 8 characters"
            if new != confirm:
                return "Passwords don't match"
            return change_password(current, new)

        return self.form_page("Change password",
                              ["Current password", "New password", "Confirm new password"],
                              "Save password", submit)

    def delete_account_page(self):
        def submit(password):
            if not password:
                return "Enter your current password"
            return backend.delete_account(password)

        return self.form_page(
            "Delete account", ["Current password"], "Permanently delete account", submit,
            warning="This permanently deletes your account, your messages in groups, and all of your "
                    "chats, including for the people you chat with. This can't be undone.",
            done=lambda: self.on_logout())  # back to the login page

    def open_form(self, index):
        self.area.setCurrentIndex(index)
        page = self.area.currentWidget()
        for field in page.fields:
            field.clear()  # never leave a password sitting in the box
        page.error_label.clear()
        page.show_box.setChecked(False)
        page.fields[0].setFocus()

    def show_settings_status(self, text):
        self.settings_status.setText(text)

    def show_privacy(self):
        for setting, box in self.privacy_boxes.items():
            box.setChecked(backend.PRIVACY[setting])

    def change_privacy(self, setting, on):
        error = backend.set_privacy(setting, on)
        self.show_privacy()  # flips it back if it wasn't saved
        self.privacy_status.setText(error or "Settings saved")

    def devices_page(self):
        """Everywhere you're logged in, with a way to log each one out."""
        rows = QWidget()
        holder = QVBoxLayout(rows)
        holder.setContentsMargins(0, 0, 0, 0)
        self.device_rows = QVBoxLayout()
        self.device_rows.setSpacing(8)
        holder.addLayout(self.device_rows)
        holder.addStretch()
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedHeight(260)
        scroll.setWidget(rows)
        self.devices_status = note()
        self.others_button = push("Log out all other devices", self.log_out_others, "danger")
        return build_page("Devices", [
            [note("These devices are logged in to your account.")],
            [scroll],
            [self.others_button],
        ], self.open_account, self.devices_status)

    def open_devices(self):
        self.show_devices()
        self.area.setCurrentIndex(DEVICES)
        self.area.currentWidget().setFocus()  # so Escape works right away

    def show_devices(self, status=None):
        while self.device_rows.count():
            old = self.device_rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        devices, error = backend.get_devices()
        self.devices_status.setText(error or status or "")
        self.others_button.setVisible(any(not device["current"] for device in devices or []))
        for device in devices or []:
            row = QFrame(objectName="device")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(12, 10, 10, 10)
            name = QLabel(objectName="title")
            name.setTextFormat(Qt.PlainText)
            name.ensurePolished()
            name.setText(name.fontMetrics().elidedText(device["name"], Qt.ElideRight, 200))
            details = QLabel("This device" if device["current"] else
                             f"{device['active']}\nAdded {device['since']}", objectName="muted")
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(name)
            texts.addWidget(details)
            layout.addLayout(texts, 1)
            if not device["current"]:
                layout.addWidget(push("Log out", lambda device=device: self.log_out_device(device), "danger"))
            self.device_rows.addWidget(row)

    def log_out_device(self, device):
        error = backend.log_out_device(device["id"])
        self.show_devices(error or f"{device['name']} has been logged out")

    def log_out_others(self):
        error = backend.reset_token()
        self.show_devices(error or "Your other devices have been logged out")

    def open_settings(self):
        self.leave_chat()
        self.open_page(SETTINGS)

    def open_account(self):
        for index in (RENAME, PASSWORD, DELETE_ACCOUNT):
            for field in self.area.widget(index).fields:
                field.clear()
        self.settings_status.clear()
        self.show_privacy()
        self.open_page(ACCOUNT)

    def pick_square_photo(self):
        """Asks for a photo and gets it ready to be a profile photo. Returns (PNG bytes, error)."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a photo", "", "Images (*.png *.jpg *.jpeg)")
        if not path:
            return None, None
        stripped = strip_metadata(path)  # before anything is sent
        image = QImage()
        if not (stripped and image.loadFromData(stripped[0])):
            return None, "Couldn't open that photo"
        # Shrunk here too, so the upload is small. The server enforces the size
        image = image.scaled(256, 256, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        image = image.copy((image.width() - 256) // 2, (image.height() - 256) // 2, 256, 256)
        return encode_image(image, "PNG"), None

    def choose_my_photo(self):
        data, error = self.pick_square_photo()
        if data:
            error = backend.set_picture(data)
        if data or error:
            self.show_settings_status(error or "Profile photo updated")
            self.my_photo.setIcon(avatar(backend.USERNAME))
