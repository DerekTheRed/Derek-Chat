"""The pieces that pages are made of."""
from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QSlider, QStyle,
    QStyleOptionButton, QVBoxLayout, QWidget, QWidgetAction,
)

import backend
from media import screen, sound, voice
from ui.icons import button_icon, draw_check, emoji_icon
from ui.style import MUTED, PAGE_WIDTH, RED

HEART = "\u2764\ufe0f"  # the quick reaction. The second part makes it the red emoji


class SeekSlider(QSlider):
    """A slider that jumps to where you press. Ordinary ones only move a step."""

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)

    def go_to(self, event):
        # The middle of the handle, which is 12px wide, should end up under the mouse
        self.setSliderPosition(QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), round(event.position().x()) - 6, max(self.width() - 12, 1)))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self.go_to(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.go_to(event)

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)


class Picture(QLabel):
    """A label that can be clicked."""
    clicked = Signal()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


MENU_ICONS = {"React": "smile", "Reply": "reply", "Copy": "copy", "Edit": "pencil", "Delete": "bin",
              "Save photo": "save", "Save file": "save"}


def popup_menu(widget, position, choices):
    """A right-click menu. Returns the choice that was picked, or None."""
    menu = QMenu(widget.window())
    menu.setObjectName("popup")
    # The system's own frame and shadow are square, so they'd show behind the rounded corners
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)
    picked = []

    def pick(choice):
        picked.append(choice)
        menu.close()

    for choice in choices:
        if choice == "Delete" and len(choices) > 1:
            menu.addSeparator()  # keeps it away from the harmless ones
        risky = choice == "Delete"
        # The heart is only its emoji, or says Remove if it's already there
        text = {"Heart": "", "Remove heart": "Remove"}.get(choice, choice)
        # Real buttons, because menus place icons differently on each version of Qt
        option = QPushButton(text, objectName="riskyoption" if risky else "option")
        if "eart" in choice or choice in MENU_ICONS:
            option.setText(f"  {text}")
            option.setIcon(emoji_icon(HEART) if "eart" in choice else
                           button_icon(MENU_ICONS[choice], RED if risky else "#d4d4d4"))
        option.setIconSize(QSize(16, 16))
        option.setAccessibleName(choice)
        option.setCursor(Qt.PointingHandCursor)
        option.clicked.connect(lambda _, choice=choice: pick(choice))
        action = QWidgetAction(menu)
        action.setDefaultWidget(option)
        menu.addAction(action)
    menu.exec(position)
    menu.deleteLater()
    return picked[0] if picked else None


def push(text, action, kind="quiet"):
    """A button. kind is "send" for the main thing to do, "danger" for risky things, or "quiet"."""
    button = QPushButton(text, objectName=kind)
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(lambda: action())
    return button


class CheckBox(QCheckBox):
    """Draws a check mark in the box when it's on. STYLE makes the box blue."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            option = QStyleOptionButton()
            self.initStyleOption(option)
            box = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, self)
            p = QPainter(self)
            draw_check(p, box)
            p.end()


class Dropdown(QPushButton):
    """Shows one of several choices. Pressing it opens them in the same menu as right clicking."""

    def __init__(self, choices):
        super().__init__(choices[0], objectName="dropdown")
        self.choices = choices
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self.choose)

    def choose(self):
        picked = popup_menu(self, self.mapToGlobal(self.rect().bottomLeft()) + QPoint(0, 4), self.choices)
        if picked:
            self.setText(picked)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        button_icon("down", MUTED).paint(p, self.width() - 26, (self.height() - 12) // 2, 12, 12)
        p.end()


class DeviceDropdown(Dropdown):
    """Chooses a microphone, speakers or a camera. action gets the ID, or "" for the system's default."""
    DEFAULT = "System default"

    def __init__(self, devices, action, room):
        """devices() lists the ID and name of each one."""
        super().__init__([self.DEFAULT])
        self.devices, self.action, self.room = devices, action, room  # the room is for the name, in pixels
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # long names shouldn't stretch the page

    def show_device(self, wanted):
        """Lists what's plugged in now, and shows the one being used."""
        self.ids = {self.DEFAULT: ""}
        for device, name in self.devices():
            name = name if len(name) <= 36 else f"{name[:35]}…"
            count, unique = 2, name
            while unique in self.ids:  # two of the same kind
                unique, count = f"{name} ({count})", count + 1
            self.ids[unique] = device
        self.choices = list(self.ids)
        self.show_name(next((name for name, device in self.ids.items() if device == wanted), self.DEFAULT))

    def show_name(self, name):
        self.picked = name
        self.ensurePolished()
        self.setText(self.fontMetrics().elidedText(name, Qt.ElideRight, self.room))

    def choose(self):
        picked = popup_menu(self, self.mapToGlobal(self.rect().bottomLeft()) + QPoint(0, 4), self.choices)
        if picked and picked != self.picked:
            self.show_name(picked)
            self.action(self.ids[picked])


def square_button(kind, name, action):
    """A blue button with just an icon, as tall as a text box."""
    button = push("", action, "square")
    button.setFixedSize(36, 36)
    button.setIcon(button_icon(kind, "#ffffff"))
    button.setIconSize(QSize(18, 18))
    button.setAccessibleName(name)  # for screen readers
    return button


def note(text="", kind="muted"):
    """Small centered text. kind can be "error" for red."""
    label = QLabel(text, objectName=kind, wordWrap=True, alignment=Qt.AlignHCenter)
    label.setTextFormat(Qt.PlainText)
    return label


def side_by_side(*buttons):
    row = QHBoxLayout()
    row.setSpacing(8)
    for button in buttons:
        row.addWidget(button, 1)
    return row


def hint(text):
    """Small text explaining what's above it in a card."""
    label = note(text)
    label.setAlignment(Qt.AlignLeft)
    return label


def card(*items):
    """A box holding check boxes or information."""
    frame = QFrame(objectName="device")
    form = QVBoxLayout(frame)
    form.setContentsMargins(14, 14, 14, 14)
    form.setSpacing(12)
    for item in items:
        form.addWidget(item) if isinstance(item, QWidget) else form.addLayout(item)
    return frame


def volume_row(action):
    """Returns a slider, and the row it's in with its percentage."""
    slider, percent = QSlider(Qt.Horizontal), QLabel("100%", objectName="value", alignment=Qt.AlignRight | Qt.AlignVCenter)
    slider.setRange(0, 500)
    slider.setPageStep(10)
    slider.setValue(100)
    percent.setFixedWidth(40)
    slider.valueChanged.connect(lambda value: percent.setText(f"{value}%"))
    slider.valueChanged.connect(action)
    row = QHBoxLayout()
    row.setSpacing(12)
    row.addWidget(slider, 1)
    row.addWidget(percent)
    return slider, row


class DeviceSettings(QFrame):
    """Your microphone, speakers, camera and volume, in a call's menu and in settings. They save themselves."""
    changed = Signal(object)  # like {"mic": its ID}, for the call you're in

    def __init__(self, wide):
        """wide puts them in two columns."""
        super().__init__(objectName="device")
        self.dropdowns = {}
        self.slider, volume = volume_row(self.change_volume)
        self.saving = QTimer(self)  # once you stop dragging, instead of at every step
        self.saving.setSingleShot(True)
        self.saving.setInterval(500)
        self.saving.timeout.connect(lambda: backend.set_client_setting("mic_volume", self.slider.value()))
        columns = []
        for name, setting, devices in (("Microphone", "mic", lambda: voice.devices(True)),
                                       ("Speakers", "speaker", lambda: voice.devices(False)),
                                       ("Camera", "camera", screen.cameras), ("Microphone volume", None, None)):
            column = QVBoxLayout()
            column.setSpacing(8)
            column.addWidget(QLabel(name))
            if setting:
                self.dropdowns[setting] = DeviceDropdown(
                    devices, lambda device, setting=setting: self.choose(setting, device), 160 if wide else 260)
                column.addWidget(self.dropdowns[setting])
            else:
                column.addLayout(volume)
            columns.append(column)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for number, column in enumerate(columns):
            grid.addLayout(column, *(divmod(number, 2) if wide else (number, 0)))
        for number in range(2 if wide else 1):
            grid.setColumnStretch(number, 1)
        form = QVBoxLayout(self)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(12)
        form.addLayout(grid)
        self.share_sound = CheckBox("Include sound when sharing my screen")
        self.share_sound.setCursor(Qt.PointingHandCursor)
        self.share_sound.clicked.connect(lambda on: backend.set_client_setting("share_sound", on))
        form.addWidget(self.share_sound)
        self.share_sound.setVisible(sound.can_catch())

    def load(self):
        """Shows what's plugged in now and what you've chosen."""
        for setting, dropdown in self.dropdowns.items():
            dropdown.show_device(backend.CLIENT[setting])
        self.share_sound.setChecked(backend.CLIENT["share_sound"])
        self.slider.setValue(backend.CLIENT["mic_volume"])

    def choose(self, setting, device):
        backend.set_client_setting(setting, device)
        self.changed.emit({setting: device})

    def change_volume(self, value):
        if value == backend.CLIENT["mic_volume"]:
            return  # load() is only showing it
        backend.CLIENT["mic_volume"] = value
        self.changed.emit({"mic_volume": value})
        self.saving.start()


def info_card(names):
    """A box of names with their values on the right. Returns it and {name: label for its value}."""
    rows, values = [], {}
    for name in names:
        values[name] = QLabel(objectName="value", alignment=Qt.AlignRight)
        values[name].setTextFormat(Qt.PlainText)
        values[name].setTextInteractionFlags(Qt.TextSelectableByMouse)  # so it can be copied
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(QLabel(name), 0, Qt.AlignTop)
        row.addWidget(values[name], 1)
        rows.append(row)
    return card(*rows), values


def status_room(label, height):
    """Space for a message, whether or not there is one, so nothing else moves when it appears."""
    room = QWidget(objectName="box")
    room.setFixedHeight(height)
    inside = QVBoxLayout(room)
    inside.setContentsMargins(0, 0, 0, 0)
    inside.addWidget(label, 0, Qt.AlignTop)
    return room


def build_page(title, groups, back, status=None, width=PAGE_WIDTH):
    """Every page beside the sidebar: a heading, groups of things, Back, then a line for messages.
    Things in a group are 8px apart and groups are 20px apart. Text by itself in the first group
    goes right under the heading. title is text or a label, and back() is also what Escape does."""
    heading = title if isinstance(title, QWidget) else QLabel(title, objectName="heading", alignment=Qt.AlignHCenter)
    groups = [list(group) for group in groups]
    if len(groups[0]) == 1 and isinstance(groups[0][0], QLabel):
        groups[0].insert(0, heading)
    else:
        groups.insert(0, [heading])
    end = [push("Back", back)]
    if status:
        end.append(status_room(status, 30))
    if isinstance(groups[-1][-1], (QPushButton, QHBoxLayout)):  # Back joins the buttons above it
        groups[-1] += end
    else:
        groups.append(end)

    box = QWidget()
    box.setFixedWidth(width)
    form = QVBoxLayout(box)
    form.setContentsMargins(0, 0, 0, 0)
    form.setSpacing(20)
    if status:
        form.addSpacing(23)  # about what the space for messages takes, so the rest is centered
    for group in groups:
        column = QVBoxLayout()  # takes no space at all if everything in it is hidden
        column.setSpacing(8)
        for item in group:
            column.addWidget(item) if isinstance(item, QWidget) else column.addLayout(item)
        form.addLayout(column)
    page = QWidget()
    QVBoxLayout(page).addWidget(box, alignment=Qt.AlignCenter)
    QShortcut(QKeySequence(Qt.Key_Escape), page, back, context=Qt.WidgetWithChildrenShortcut)
    return page


def line(vertical=False):
    divider = QFrame(objectName="line")
    divider.setFixedWidth(1) if vertical else divider.setFixedHeight(1)
    return divider
