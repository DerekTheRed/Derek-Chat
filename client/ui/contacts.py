"""How chats look in the sidebar."""
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

import backend
from backend import active_label, ACTIVITY, STATUS
from ui.icons import button_icon
from ui.style import BLUE, MUTED, RED, sidebar_font

SUBTITLE, STATE, PICTURE, CHAT_ID, COUNT, ONLINE, GROUP, MUTED_CHAT, PINNED, IN_CALL, BLOCKED, FROM_HOST = [Qt.UserRole + i for i in range(12)]  # extra data on each sidebar item


def sort_key(name):
    """Pinned chats first, in the order they were pinned. Then invites to you, ones you sent,
    and the rest by newest message. Biggest goes first."""
    place = backend.pin_place(name)
    if place is not None:
        return 3, -place, ""
    last, created = ACTIVITY[name]
    priority = {"invite": 2, "waiting": 1}.get(STATUS[name], 0)
    return priority, 0, last or created


def is_online(name):
    return active_label(name) == "Online"


class ContactDelegate(QStyledItemDelegate):
    """Draws a sidebar row: picture, name, and a line underneath."""

    def sizeHint(self, option, index):
        return QSize(0, 54)

    def paint(self, painter, option, index):
        painter.save()
        row, state = option.rect, index.data(STATE)
        selected = bool(option.state & QStyle.State_Selected)

        background = "#0b0b0b"  # the sidebar's own color
        if state == "invite":  # blue, so it stands out
            background = "#17325f" if selected else "#0f2347"
            painter.fillRect(row, QColor(background))
            painter.fillRect(row.x(), row.y(), 3, row.height(), QColor(BLUE))
        elif selected:
            background = "#1f1f1f"
            painter.fillRect(row, QColor(background))
        if state == "waiting":  # grey bar: pending, but nothing for you to do
            painter.fillRect(row.x(), row.y(), 3, row.height(), QColor("#5a5a5a"))

        index.data(Qt.DecorationRole).paint(painter, row.x() + 12, row.y() + 9, 36, 36)
        if index.data(ONLINE):  # blue dot on the picture's bottom right corner
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(background))  # a ring that separates it from the picture
            painter.drawEllipse(row.x() + 36, row.y() + 33, 14, 14)
            painter.setBrush(QColor(BLUE))
            painter.drawEllipse(row.x() + 38, row.y() + 35, 10, 10)

        unread = index.data(COUNT) or 0
        badge = 0  # room the badge takes from the text
        if unread:  # a blue pill with the number, on the right
            number = "99+" if unread > 99 else str(unread)
            font = sidebar_font()
            font.setPixelSize(10)
            font.setBold(True)
            painter.setFont(font)
            size = max(18, painter.fontMetrics().horizontalAdvance(number) + 10)
            pill = QRect(row.right() - 11 - size, row.y() + (row.height() - 18) // 2, size, 18)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#4a4a4a" if index.data(MUTED_CHAT) else BLUE))
            painter.drawRoundedRect(pill, 9, 9)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(pill, Qt.AlignCenter, number)
            badge = size + 8

        font = sidebar_font()
        font.setPixelSize(13)
        font.setWeight(QFont.Bold if selected or unread or state == "invite" else QFont.Medium)
        painter.setFont(font)
        bright = selected or unread or state == "invite" or option.state & QStyle.State_MouseOver
        painter.setPen(QColor("#ffffff" if bright else "#8a8a8a"))
        x, width = row.x() + 58, row.width() - 70 - badge
        inset = 0
        # The most important ones come first
        icons = [("blocked", RED)] if index.data(BLOCKED) else []
        if state == "nokey":
            icons.append(("lock", RED))
        if index.data(IN_CALL):
            icons.append(("phone", "#ffffff" if bright else "#8a8a8a"))
        if index.data(FROM_HOST):  # a server notice
            icons.append(("notice", "#ffffff" if bright else "#8a8a8a"))
        if index.data(PINNED):
            icons.append(("pin", "#ffffff" if bright else "#8a8a8a"))
        if index.data(MUTED_CHAT):
            icons.append(("muted", "#8a8a8a"))
        if index.data(GROUP):
            icons.append(("people", "#ffffff" if bright else "#8a8a8a"))
        for kind, color in icons:
            button_icon(kind, color).paint(painter, x + inset, row.y() + 12, 14, 14)
            inset += 20
        name = painter.fontMetrics().elidedText(index.data(Qt.DisplayRole), Qt.ElideRight, width - inset)
        painter.drawText(x + inset, row.y() + 24, name)

        font.setPixelSize(11)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor("#7fb0ff" if state == "invite" else MUTED))
        subtitle = painter.fontMetrics().elidedText(index.data(SUBTITLE), Qt.ElideRight, width)
        painter.drawText(x, row.y() + 41, subtitle)
        painter.restore()
