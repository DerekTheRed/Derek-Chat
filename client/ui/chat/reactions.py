"""Reactions, and the emoji picker."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

import backend
from ui.widgets import card, push
from utils.emojis import EMOJIS, is_emoji


class ReactionsPart:
    """Part of ChatWindow, which has everything that this uses."""

    def fill_reactions(self, area, message):
        """The emojis under a message. Clicking one makes it yours, or removes yours."""
        grid = area.layout()
        while grid.count():
            grid.takeAt(0).widget().deleteLater()
        for i, reaction in enumerate(message["reactions"]):
            emoji, count = reaction["emoji"], reaction["count"]
            button = QPushButton(emoji if count == 1 else f"{emoji} {count}",
                                 objectName="myreaction" if reaction["mine"] else "reaction")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(
                lambda _, emoji=emoji: self.toggle_reaction(message["id"], emoji))
            grid.addWidget(button, i // 8, i % 8)
        area.setVisible(bool(message["reactions"]))

    def toggle_reaction(self, message_id, emoji):
        item = self.contacts.currentItem()
        # Looked up again, because reactions may have changed since it was drawn
        message = next((m for m in self.shown or [] if m["id"] == message_id), None)
        if not (item and message):
            return
        # One each: a new emoji replaces yours, and the same one again removes it
        mine = next((reaction["emoji"] for reaction in message["reactions"] if reaction["mine"]), None)
        self.show_error(backend.react(message_id, None if emoji == mine else emoji, item.text()))
        self.refresh()

    def emoji_picker(self):
        """A searchable grid of every emoji, drawn over the window."""
        shade = QFrame(self, objectName="shade")
        card = QFrame(objectName="card")
        card.setFixedSize(420, 380)
        self.emoji_search = QLineEdit(placeholderText="Search or paste an emoji")
        self.emoji_search.textChanged.connect(self.show_emojis)
        self.emoji_search.returnPressed.connect(lambda: self.pick_emoji(self.emoji_list.item(0)))
        self.emoji_list = QListWidget()
        self.emoji_list.setViewMode(QListWidget.IconMode)
        self.emoji_list.setMovement(QListWidget.Static)
        self.emoji_list.setResizeMode(QListWidget.Adjust)
        self.emoji_list.setUniformItemSizes(True)
        self.emoji_list.setGridSize(QSize(42, 42))
        self.emoji_list.setTextElideMode(Qt.ElideNone)
        self.emoji_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.emoji_list.setCursor(Qt.PointingHandCursor)
        self.emoji_list.setFocusPolicy(Qt.NoFocus)
        self.emoji_list.itemClicked.connect(self.pick_emoji)
        form = QVBoxLayout(card)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(8)
        form.addWidget(self.emoji_search)
        form.addWidget(self.emoji_list, 1)
        form.addWidget(push("Cancel", self.close_picker))
        QVBoxLayout(shade).addWidget(card, alignment=Qt.AlignCenter)
        QShortcut(QKeySequence(Qt.Key_Escape), shade, self.close_picker,
                  context=Qt.WidgetWithChildrenShortcut)
        shade.hide()
        return shade

    def show_emojis(self, search=""):
        search = search.strip()
        words = search.lower().split()
        if is_emoji(search):  # typed or pasted, so skin tones work too
            matches = [(search, "")]
        else:
            matches = [(emoji, name) for emoji, name in EMOJIS
                       if all(word in name.lower() for word in words)]
        self.emoji_list.clear()
        for emoji, name in matches:
            item = QListWidgetItem(emoji)
            item.setTextAlignment(Qt.AlignCenter)
            item.setSizeHint(QSize(42, 42))
            self.emoji_list.addItem(item)

    def open_picker(self, message):
        self.reacting = message["id"]
        self.emoji_search.clear()
        self.show_emojis()
        self.emoji_list.scrollToTop()
        self.picker.setGeometry(self.rect())
        self.picker.show()
        self.picker.raise_()
        self.emoji_search.setFocus()

    def close_picker(self):
        if self.reacting is not None:
            self.reacting = None
            self.picker.hide()
            self.input.setFocus()

    def pick_emoji(self, item):
        message_id = self.reacting
        if item and message_id is not None:
            emoji = item.text()
            self.close_picker()
            self.toggle_reaction(message_id, emoji)
