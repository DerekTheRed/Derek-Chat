"""Inviting people and making groups."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

import backend
from backend import accept, decline, invite
from ui.icons import icon_button
from ui.pages import NEW_CHAT, NEW_GROUP
from ui.widgets import build_page, CheckBox, note, push


class NewChatsPart:
    """Part of ChatWindow, which has everything that this uses."""

    def sync_choice(self):
        """For new chats. Returns the check box, and the row it's in with a button that explains it."""
        box = CheckBox("Sync chat key")
        box.setCursor(Qt.PointingHandCursor)
        help_button = icon_button("help", "What's this?")
        help_button.clicked.connect(lambda: self.ask_about_sync(box.isChecked(), box.setChecked))
        holder = QWidget()
        row = QHBoxLayout(holder)
        help_button.setFixedSize(22, 22)  # smaller than usual, so it doesn't push the rows around it apart
        row.setContentsMargins(2, 4, 0, 0)
        row.setSpacing(4)
        row.addWidget(box)
        row.addStretch()
        row.addWidget(help_button)
        return box, holder

    def submit_key(self):
        item, key = self.contacts.currentItem(), self.key_box.text().strip()
        if not (item and key):
            return
        # Either key works here, so try the one that opens everything first
        error = "Locked"
        if backend.VAULT_STATE == "locked":
            error = backend.unlock_account(key)
        if error:
            error = backend.add_key(item.text(), key)
        if not error:
            self.key_box.clear()
            self.refresh()  # shows the messages right away
            self.input.setFocus()
        self.show_error(error)

    def new_chat_page(self):
        """For a chat with one person. It switches places with the group page, so Back leaves from either one."""
        self.invite_input = QLineEdit(placeholderText="Username")
        self.invite_input.returnPressed.connect(self.send_invite)
        self.invite_error = note(kind="error")
        self.invite_sync, self.invite_sync_row = self.sync_choice()
        return build_page("New chat", [
            [note("Enter someone's username to invite them to chat.")],
            [self.invite_input, self.invite_sync_row],
            [push("Send invite", self.send_invite, "send"),
             push("New group instead", self.open_new_group)],
        ], self.close_page, self.invite_error)

    def new_group_page(self):
        self.group_input = QLineEdit(placeholderText="Group name")
        self.group_input.setMaxLength(40)
        self.group_input.returnPressed.connect(self.create_group)
        self.group_error = note(kind="error")
        self.group_sync, self.group_sync_row = self.sync_choice()
        return build_page("New group", [
            [note("You'll be the group's owner, so only you can add and remove people. "
                  "The server can see who's in it, but not its name, photo or messages.")],
            [self.group_input, self.group_sync_row],
            [push("Create group", self.create_group, "send"),
             push("New chat instead", self.open_new_dm)],
        ], self.close_page, self.group_error)

    def open_new_dm(self):
        """Switches back from the group page."""
        self.invite_input.clear()
        self.invite_error.clear()
        self.invite_sync.setChecked(self.group_sync.isChecked())  # in case you already chose
        self.area.setCurrentIndex(NEW_CHAT)
        self.invite_input.setFocus()

    def open_new_group(self):
        self.group_input.clear()
        self.group_error.clear()
        self.group_sync.setChecked(self.invite_sync.isChecked())  # in case you already chose
        self.area.setCurrentIndex(NEW_GROUP)
        self.group_input.setFocus()

    def create_group(self):
        name = " ".join(self.group_input.text().split())
        if not name:
            self.group_error.setText("Enter a name for the group")
            return
        chat_id, error = backend.create_group(name, self.group_sync.isChecked())
        if error:
            self.group_error.setText(error)
            return
        self.update_contacts()
        self.show_chat(chat_id)
        self.open_members()  # nobody else is in it yet

    def open_new_chat(self):
        self.leave_chat()
        self.invite_input.clear()
        self.invite_error.clear()
        self.invite_sync.setChecked(True)
        self.area.setCurrentIndex(NEW_CHAT)
        self.invite_input.setFocus()

    def send_invite(self):
        username = self.invite_input.text().strip()
        if not username:
            return
        error = invite(username, self.invite_sync.isChecked())
        self.invite_error.setText(error or "")
        if not error:
            self.update_contacts()
            for match in self.contacts.findItems(username, Qt.MatchExactly):
                self.contacts.setCurrentItem(match)
            self.close_page()

    def accept_invite(self):
        error = accept(self.contacts.currentItem().text())
        self.show_error(error)
        self.refresh()
        self.input.setFocus()

    def decline_invite(self):
        error = decline(self.contacts.currentItem().text())
        self.show_error(error)
        self.refresh()
