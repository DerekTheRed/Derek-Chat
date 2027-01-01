"""A chat's info page, and the ones it leads to."""
import math

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget

import backend
from backend import CHAT_IDS, safety_number, STATUS
from ui.images import avatar, qr_picture
from ui.pages import ACCOUNT_KEY, INFO, MEMBERS_PAGE, MUTE, SHOW_KEY, UNLOCK
from ui.style import RED
from ui.widgets import build_page, Dropdown, note, push, side_by_side

MUTE_UNITS = {"Minutes": 60, "Hours": 3600, "Days": 86400, "Weeks": 604800}  # in seconds
# The same wherever you can choose this, so it has to fit both turning it on and turning it off
SYNC_HELP = ("If a chat key is synced, the server keeps a copy of it for your other devices. The copy is "
             "encrypted with your account key, so the server can't read it or your messages.\n\n"
             "If the key isn't synced, the server has no copy, so your account key can't unlock the chat on other "
             "devices. You'd have to enter the chat key there instead. If you lose every device that has "
             "the key, you can't get the messages back.")


class InfoPart:
    """Part of ChatWindow, which has everything that this uses."""

    def info_page(self):
        """Details about the open chat, including the number to verify it with."""
        self.info_name = QLabel(objectName="heading", alignment=Qt.AlignHCenter)
        self.info_name.setTextFormat(Qt.PlainText)
        self.info_number = QLabel(objectName="safety", alignment=Qt.AlignHCenter)
        self.info_number.setTextInteractionFlags(Qt.TextSelectableByMouse)  # so it can be copied
        self.info_title, self.info_help, self.info_details = note("Safety number"), note(), note()
        self.info_details.setTextInteractionFlags(Qt.TextSelectableByMouse)  # so the ID can be copied
        self.show_key_button = push("Show chat key", self.open_show_key, "danger")
        self.sync_key_button = push("Stop syncing", self.toggle_key_sync, "danger")
        self.delete_chat_button = push("Delete chat", self.confirm_delete_chat, "danger")
        self.members_button = push("Members", self.open_members)
        self.photo_choice_button = push("Change photo", self.choose_group_photo)
        self.mute_button = push("Mute", self.toggle_mute)
        self.pin_button = push("Pin", self.toggle_pin)
        self.verify_button = push("Verify", self.toggle_verified)
        self.leave_button = push("Leave group", self.confirm_leave, "danger")
        self.block_button = push("Block", self.toggle_block, "danger")
        return build_page(self.info_name, [
            [self.info_title, self.info_number, self.info_help],
            [side_by_side(self.members_button, self.photo_choice_button),
             side_by_side(self.verify_button, self.pin_button, self.mute_button),
             side_by_side(self.show_key_button, self.sync_key_button),
             side_by_side(self.leave_button, self.block_button, self.delete_chat_button)],
        ], self.close_page, self.info_details)

    def safety_help(self, contact):
        group = backend.GROUPS.get(contact)
        if group:
            way_out = "delete" if group["owner"] == backend.MY_ID else "leave"  # only the owner can delete it
            return ("Compare this number with the other members outside of Derek Chat. If they match, "
                    f"nobody is intercepting this group. Otherwise, {way_out} this group and start a new one. "
                    "This number changes when people join or leave.")
        return (f"Compare this number with {contact} outside of Derek Chat. If they match, "
                "nobody is intercepting this chat. Otherwise, delete this chat and start a new one.")

    def fill_info(self, contact):
        number, status = safety_number(contact), STATUS[contact]
        group = backend.GROUPS.get(contact)
        self.info_name.setText(contact)
        self.info_number.setText(number or "")
        for label in (self.info_title, self.info_number, self.info_help):
            label.setVisible(bool(number))  # there isn't one without the chat's key
        self.info_help.setText(self.safety_help(contact))
        checked = backend.verification(contact)
        self.info_title.setText({"verified": "Safety number · Verified",
                                 "changed": "Safety number · Changed since you verified it"}.get(checked, "Safety number"))
        self.info_title.setStyleSheet(f"color: {RED};" if checked == "changed" else "")
        self.verify_button.setText("Unverify" if checked == "verified" else "Verify")
        self.verify_button.setVisible(bool(number))
        self.show_key_button.setVisible(bool(number))  # there's no key to show otherwise
        synced = backend.key_synced(contact)
        self.sync_key_button.setText("Stop syncing" if synced else "Sync chat key")
        self.sync_key_button.setVisible(synced is not None)
        # Pending invites already have their own decline or cancel button
        inside = status in ("ready", "nokey", "old") or bool(group and group["state"] == "joined")
        self.delete_chat_button.setVisible(inside and (not group or group["owner"] == backend.MY_ID))
        self.delete_chat_button.setText("Delete group" if group else "Delete chat")
        self.leave_button.setVisible(inside and bool(group))
        self.block_button.setVisible(not group)
        self.block_button.setText("Unblock" if backend.is_blocked(contact) else "Block")
        self.members_button.setVisible(inside and bool(group))
        self.photo_choice_button.setVisible(bool(group) and status == "ready")
        muted = backend.mute_label(contact)
        self.mute_button.setText("Unmute" if muted else "Mute")
        self.mute_button.setVisible(inside)
        self.pin_button.setText("Pin" if backend.pin_place(contact) is None else "Unpin")
        self.pin_button.setVisible(inside)
        self.info_details.setText(f"Chat ID: {CHAT_IDS[contact]}" + (f"\n{muted}" if muted else ""))

    def open_info(self):
        item = self.contacts.currentItem()
        if item:
            self.fill_info(item.text())
            self.area.setCurrentIndex(INFO)
            self.area.currentWidget().setFocus()  # so Escape works right away

    def toggle_block(self):
        item = self.contacts.currentItem()
        if not item or not backend.MEMBERS.get(item.text()):
            return
        name = item.text()
        user_id, on = backend.MEMBERS[name][0], not backend.is_blocked(name)

        def change():
            error = backend.set_blocked(user_id, on)
            self.update_contacts()
            if name in CHAT_IDS:
                self.fill_info(name)
            if error:
                self.ask("Couldn't save that change", f"{error.rstrip('.')}.", change, "Try again")

        if not on:
            change()
            return
        self.ask(f"Block {name}?",
                 f"{name} won't be able to message or call you, or invite you to anything, and will be told you've "
                 "blocked them if they try. You won't be able to message them either.\n\n"
                 "This chat stays here until you delete it. If you're both in a group, you'll still see each "
                 "other's messages there.", change, "Block")

    def toggle_key_sync(self):
        """Whether the server keeps an encrypted copy of the open chat's key."""
        item = self.contacts.currentItem()
        if not item:
            return
        chat = item.text()

        def change(on):
            error = backend.set_key_synced(chat, on)
            if chat in CHAT_IDS:
                self.fill_info(chat)
            if error:
                self.ask("Couldn't save that change", f"{error.rstrip('.')}.", lambda: change(on), "Try again")

        self.ask_about_sync(backend.key_synced(chat), change)

    def ask_about_sync(self, synced, change):
        """Explains syncing and offers to switch it. change gets whether it should be on."""
        if synced:
            self.ask("Chat key syncing", SYNC_HELP, lambda: change(False), "Stop syncing")
        else:
            self.ask("Chat key syncing", SYNC_HELP, lambda: change(True), "Sync chat key")

    def mute_page(self):
        self.mute_input = QLineEdit(placeholderText="Number")
        self.mute_input.setValidator(QIntValidator(1, 9999, self))
        self.mute_input.returnPressed.connect(self.mute_custom)
        self.mute_unit = Dropdown(list(MUTE_UNITS))
        self.mute_error = note(kind="error")
        return build_page("Mute", [
            [note("You won't get notifications from this chat. Unread messages still show in the "
                  "sidebar. This only affects this device.")],
            [side_by_side(self.mute_input, self.mute_unit), push("Mute", self.mute_custom, "send")],
            [push("Until I turn it back on", lambda: self.mute_for(math.inf))],
        ], self.open_info, self.mute_error)

    def toggle_verified(self):
        item = self.contacts.currentItem()
        if not item:
            return
        name = item.text()

        def change(on):
            if name in CHAT_IDS:
                backend.set_verified(name, on)
                self.fill_info(name)

        if backend.verification(name) == "verified":
            change(False)
            return
        self.ask("Do the numbers match?", "Only continue if you compared the safety number with them in person or on a "
                 "call outside of Derek Chat. You'll be warned if it ever changes."
                 + (" In a group, that also happens when someone joins or leaves." if name in backend.GROUPS else ""),
                 lambda: change(True), "They match", "send")

    def toggle_pin(self):
        item = self.contacts.currentItem()
        if item:
            backend.set_pinned(item.text(), backend.pin_place(item.text()) is None)
            self.fill_info(item.text())
            self.update_contacts()  # moves it

    def toggle_mute(self):
        item = self.contacts.currentItem()
        if not item:
            return
        if backend.muted_until(item.text()) is not None:
            backend.unmute(item.text())
            self.fill_info(item.text())
            self.update_contacts()
            return
        self.mute_input.setText("1")
        self.mute_input.selectAll()  # so typing replaces it
        self.mute_unit.setText("Hours")
        self.mute_error.clear()
        self.area.setCurrentIndex(MUTE)
        self.mute_input.setFocus()

    def mute_custom(self):
        number = self.mute_input.text()
        if not number.isdecimal() or int(number) == 0:
            self.mute_error.setText("Enter a number, like 30")
        else:
            self.mute_for(int(number) * MUTE_UNITS[self.mute_unit.text()])

    def mute_for(self, seconds):
        item = self.contacts.currentItem()
        if item:
            backend.mute(item.text(), seconds)
            self.update_contacts()
            self.open_info()  # which says when it ends

    def show_key_page(self):
        """The chat's key, to copy to another of your devices."""
        self.key_picture = QLabel(alignment=Qt.AlignHCenter)
        self.key_help = note()
        self.key_text = QLabel(objectName="safety", alignment=Qt.AlignHCenter)
        self.key_text.setTextFormat(Qt.PlainText)
        self.key_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return build_page("Chat key", [
            [self.key_help],
            [self.key_picture, self.key_text],
            [note("Never share it. Anyone with this key could read everything in this chat, "
                  "and the key can't be changed.")],
        ], self.open_info)

    def open_show_key(self):
        item = self.contacts.currentItem()
        key = backend.encryption_key(item.text()) if item else None
        if key:
            self.key_help.setText(
                "This is your own key to the group, so everyone's is different. Use it to open the group "
                "on another of your devices." if item.text() in backend.GROUPS else
                "Use this to open the chat on another of your devices.")
            self.key_picture.setPixmap(qr_picture(key))
            self.key_text.setText(f"{key[:22]}\n{key[22:]}")  # two lines, so it fits
            self.area.setCurrentIndex(SHOW_KEY)
            self.area.currentWidget().setFocus()  # so Escape works right away

    def forget_key(self, index):
        """Never leaves a key sitting on a page you've left."""
        if index != SHOW_KEY:
            self.key_picture.clear()
            self.key_text.clear()
        if index != ACCOUNT_KEY:
            self.account_picture.clear()
            self.account_text.clear()
        if index != UNLOCK:
            self.unlock_input.clear()

    def members_page(self):
        """Who's in the open group. Only the owner can change it."""
        rows = QWidget()
        holder = QVBoxLayout(rows)
        holder.setContentsMargins(0, 0, 0, 0)
        self.member_rows = QVBoxLayout()
        self.member_rows.setSpacing(8)
        holder.addLayout(self.member_rows)
        holder.addStretch()
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedHeight(240)
        scroll.setWidget(rows)
        self.members_drawn = None  # what the rows were last made from
        self.member_input = QLineEdit(placeholderText="Username")
        self.member_input.returnPressed.connect(self.add_member)
        self.add_button = push("Invite", self.add_member, "send")
        add = QHBoxLayout()
        add.setSpacing(8)
        add.addWidget(self.member_input, 1)
        add.addWidget(self.add_button)
        self.members_status = note()
        return build_page("Members", [[scroll], [add]], self.open_info, self.members_status)

    def open_members(self):
        item = self.contacts.currentItem()
        if item and item.text() in backend.GROUPS:
            self.member_input.clear()
            self.members_status.clear()
            self.members_drawn = None
            self.fill_members(item.text())
            self.area.setCurrentIndex(MEMBERS_PAGE)
            (self.area.currentWidget() if self.member_input.isHidden() else self.member_input).setFocus()

    def fill_members(self, contact):
        group = backend.GROUPS.get(contact)
        if not group or [contact, group["owner"], group["people"]] == self.members_drawn:
            return  # redrawing for nothing would interrupt a click
        self.members_drawn = [contact, group["owner"], group["people"]]
        in_charge = group["owner"] == backend.MY_ID
        self.member_input.setVisible(in_charge)
        self.add_button.setVisible(in_charge)
        while self.member_rows.count():
            old = self.member_rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for person in group["people"]:
            row = QFrame(objectName="device")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(12, 10, 10, 10)
            layout.setSpacing(10)
            you = person["id"] == backend.MY_ID
            picture = QLabel()
            picture.setPixmap(avatar(person["name"], person["id"]).pixmap(QSize(36, 36), self.devicePixelRatioF()))
            layout.addWidget(picture)
            name = QLabel(f"{person['name']} (you)" if you else person["name"], objectName="title")
            name.setTextFormat(Qt.PlainText)
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(name)
            texts.addWidget(QLabel({"invited": "Invited", "joining": "Joining"}.get(person["state"]) or
                                   ("Owner" if person["id"] == group["owner"] else "Member"),
                                   objectName="muted"))
            layout.addLayout(texts, 1)
            if in_charge and not you:
                layout.addWidget(push("Remove", lambda person=person: self.confirm_remove(person), "danger"))
            self.member_rows.addWidget(row)

    def add_member(self):
        item, username = self.contacts.currentItem(), self.member_input.text().strip()
        if item and username:
            error = backend.add_to_group(item.text(), username)
            self.members_status.setText(error or f"{username} has been invited")
            if not error:
                self.member_input.clear()
            self.refresh()

    def confirm_remove(self, person):
        item = self.contacts.currentItem()
        if not item:
            return
        chat_id = CHAT_IDS[item.text()]

        def remove():
            name = next((n for n, i in CHAT_IDS.items() if i == chat_id), None)
            error = backend.remove_from_group(name, person["id"]) if name else None
            self.members_status.setText(error or f"{person['name']} has been removed")
            self.refresh()

        self.ask(f"Remove {person['name']}?", "They won't be able to read new messages. "
                 "They may still have copies of old ones.", remove, "Remove")

    def confirm_leave(self):
        item = self.contacts.currentItem()
        if not item:
            return
        chat_id, group = CHAT_IDS[item.text()], backend.GROUPS[item.text()]
        joined = sum(person["state"] == "joined" for person in group["people"])

        def leave():
            name = next((n for n, i in CHAT_IDS.items() if i == chat_id), None)
            error = backend.leave_group(name) if name else None
            self.close_page()
            self.show_error(error)
            self.refresh()

        text = "You'll need a new invite to come back. Messages you've sent will stay."
        if joined == 1:
            text = "You're the only one here, so this permanently deletes the group."
        elif group["owner"] == backend.MY_ID:
            text += " Whoever has been in the group longest will be the new owner."
        self.ask(f"Leave {item.text()}?", text, leave, "Leave")

    def choose_group_photo(self):
        item = self.contacts.currentItem()
        if not item:
            return
        chat_id = CHAT_IDS[item.text()]
        data, error = self.pick_square_photo()
        name = next((n for n, i in CHAT_IDS.items() if i == chat_id), None)
        if data and name:
            error = backend.set_group_picture(name, data)
        if data or error:
            self.close_page()
            self.show_error(error)
            self.refresh()

    def confirm_delete_chat(self):
        item = self.contacts.currentItem()
        if item:
            chat_id = CHAT_IDS[item.text()]
            group = item.text() in backend.GROUPS
            self.ask("Delete group?" if group else "Delete chat?",
                     f"This permanently deletes the {'group' if group else 'chat'} and all of its messages for "
                     f"{'everyone in it' if group else 'you and ' + item.text()}. This can't be undone.", lambda: self.delete_chat(chat_id))

    def delete_chat(self, chat_id):
        # Looked up by ID, so it's still the right chat if their name just changed
        name = next((n for n, i in CHAT_IDS.items() if i == chat_id), None)
        error = backend.delete_chat(name) if name else None
        if error:
            self.close_page()
            self.show_error(error)
        else:
            self.refresh()  # takes it out of the sidebar
