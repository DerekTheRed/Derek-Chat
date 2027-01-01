"""Shows photos, videos, sound and shared screens."""
from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import backend
from backend import extension
from media import screen
from ui.icons import button_icon, icon_button
from ui.multimedia import QAudioOutput, QMediaPlayer, QVideoSink
from ui.reader import Reader
from ui.style import ERROR_SECONDS, FOOTER, HEADER, MUTED, RED
from ui.widgets import line, SeekSlider
from utils.file_kinds import CODE_NAMES, PROSE, VIDEO

MAX_LINE = 5000  # characters shown of each line, because very long ones are slow too


class Stage(QWidget):
    """The middle of the media viewer. Draws a photo you can zoom and drag, or a video's current frame."""
    clicked = Signal(bool)  # whether it was on the picture
    double_clicked = Signal()
    moved = Signal()  # the mouse, to bring back hidden controls
    resized = Signal()
    MAX_ZOOM = 8

    def __init__(self, parent):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.image = None
        self.text = ""  # shown when there's no picture
        self.symbol = None  # an icon above the text
        self.zoomable = False
        self.fill = False  # whether a small photo is made as big as fits
        self.reset_zoom()

    def show_image(self, image, zoomable=True):
        self.image, self.zoomable, self.small = image, zoomable, None
        self.reset_zoom()

    def next_image(self, image):
        """Replaces what's shown without changing the zoom."""
        same = (image.width(), image.height()) == (self.image.width(), self.image.height())
        self.image, self.small = image, None
        self.update() if same else self.reset_zoom()

    def show_text(self, text, symbol=None):
        self.image, self.zoomable, self.text, self.symbol = None, False, text, symbol
        self.reset_zoom()

    def show_frame(self, frame):
        if frame.isValid():
            self.image = frame.toImage()
            self.update()

    def reset_zoom(self):
        self.zoom, self.offset, self.pressed, self.dragging = 1.0, QPointF(0, 0), None, False
        self.small = None  # a smoothly shrunk copy, for when it's drawn much smaller than it is
        self.unsetCursor()
        self.update()

    def picture_rect(self):
        """Where the picture goes. Photos never start out bigger than they really are, but videos fill the space."""
        ratio = self.devicePixelRatioF()
        width, height = self.image.width() / ratio, self.image.height() / ratio
        if not width or not height:
            return QRectF()
        fit = min(self.width() / width, self.height() / height)
        scale = (min(fit, 1) if self.zoomable and not self.fill else fit) * self.zoom
        width, height = width * scale, height * scale
        return QRectF((self.width() - width) / 2 + self.offset.x(), (self.height() - height) / 2 + self.offset.y(),
                      width, height)

    def set_zoom(self, zoom, point=None):
        """Zooms while keeping what's under the point where it is."""
        if not self.zoomable or self.image is None:
            return
        zoom = max(1.0, min(self.MAX_ZOOM, zoom))
        middle = QPointF(self.width() / 2, self.height() / 2)
        point = (point or middle) - middle
        self.offset = point - (point - self.offset) * (zoom / self.zoom)
        self.zoom = zoom
        self.keep_inside()
        self.setCursor(Qt.OpenHandCursor) if zoom > 1 else self.unsetCursor()
        self.update()

    def keep_inside(self):
        """So a photo can't be dragged out of view."""
        picture = self.picture_rect()
        across, down = max((picture.width() - self.width()) / 2, 0), max((picture.height() - self.height()) / 2, 0)
        self.offset = QPointF(max(-across, min(across, self.offset.x())), max(-down, min(down, self.offset.y())))

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.black)
        if self.image is not None and not self.image.isNull():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            target, picture = self.picture_rect(), self.image
            size = (target.size() * self.devicePixelRatioF()).toSize()
            if self.zoomable and size.width() < picture.width() * 0.7 and not size.isEmpty():
                if self.small is None or self.small.size() != size:
                    self.small = picture.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                picture = self.small
            p.drawImage(target, picture, QRectF(picture.rect()))
        else:
            middle = self.rect().center()
            if self.symbol:
                button_icon(self.symbol, MUTED).paint(p, middle.x() - 32, middle.y() - 50, 64, 64)
            p.setPen(QColor(MUTED))
            p.drawText(self.rect().adjusted(20, 70 if self.symbol else 0, -20, 0), Qt.AlignCenter | Qt.TextWordWrap, self.text)
        p.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.image is not None:
            self.keep_inside()
        self.resized.emit()

    def wheelEvent(self, event):
        self.set_zoom(self.zoom * 1.0015 ** event.angleDelta().y(), event.position())
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.pressed, self.last, self.dragging = event.position(), event.position(), False

    def mouseMoveEvent(self, event):
        self.moved.emit()
        if self.pressed is None:
            return
        if not self.dragging and (event.position() - self.pressed).manhattanLength() > 5:
            self.dragging = True
            if self.zoom > 1:
                self.setCursor(Qt.ClosedHandCursor)
        if self.dragging and self.zoom > 1:
            self.offset += event.position() - self.last
            self.keep_inside()
            self.update()
        self.last = event.position()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self.pressed is None:
            return
        clicked, self.pressed, self.dragging = not self.dragging, None, False
        if self.zoom > 1:
            self.setCursor(Qt.OpenHandCursor)
        if clicked:
            self.clicked.emit(self.image is not None and self.picture_rect().contains(event.position()))

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.pressed = None  # so letting go doesn't count as another click
        if self.zoomable:
            self.set_zoom(1 if self.zoom > 1 else 2.5, event.position())
        self.double_clicked.emit()


class MediaViewer(QFrame):
    """Shows photos, videos, audio and text over the whole window, or the whole screen. Everything is played
    straight from memory, so it's never saved to disk."""
    closed = Signal()
    step = Signal(int)  # -1 for the one before, 1 for the next
    screen_left = Signal()  # it was showing someone's screen or camera, and isn't anymore
    screen_volume = Signal(int)  # how loud its sound should be, in percent
    copy = Signal()
    save = Signal()
    HIDE_AFTER = 2500  # how long the controls stay on a full screen video, in milliseconds

    def __init__(self, parent):
        super().__init__(parent, objectName="viewer")
        self.home = parent
        self.setFocusPolicy(Qt.StrongFocus)  # it handles every key itself, so nothing in it takes focus
        self.setMouseTracking(True)
        self.full = False
        self.showing = None  # ID of the message it's from, or None for a profile photo
        self.kind = None  # "photo", "video", "audio", "text", "screen", or None while loading
        self.media = None  # made the first time something plays, because it's slow to start
        self.buffer = None
        self.failed = False
        self.screen_sound = False  # whether the screen it's showing has sound
        self.around = False, False  # whether there's something before and after this
        self.loudness = backend.CLIENT["media_volume"] or 100  # for turning the sound back on

        self.title = QLabel(objectName="me")
        self.title.setTextFormat(Qt.PlainText)
        self.details = QLabel(objectName="muted")
        self.details.setTextFormat(Qt.PlainText)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addStretch()
        titles.addWidget(self.title)
        titles.addWidget(self.details)
        titles.addStretch()
        self.copy_button = self.button("copy", "Copy", self.copy.emit)
        self.save_button = self.button("save", "Save", self.save.emit)
        self.full_button = self.button("expand", "Full screen", self.toggle_full)
        self.stage = Stage(self)  # made first, so the bars are on top of it
        self.top = QFrame(self, objectName="mediabar")
        row = QHBoxLayout(self.top)
        row.setContentsMargins(14, 0, 12, 0)
        row.setSpacing(4)
        row.addLayout(titles, 1)
        for button in (self.copy_button, self.save_button, self.full_button, self.button("close", "Close", self.finish)):
            row.addWidget(button)

        self.stage.clicked.connect(self.stage_clicked)
        self.stage.double_clicked.connect(self.stage_double_clicked)
        self.stage.moved.connect(self.show_controls)
        self.stage.resized.connect(self.place_arrows)
        self.reader = Reader(self)
        self.reader.copy_picked.connect(self.copy.emit)
        self.text = ""  # all of it, even if the reader leaves some out
        self.arrows = []
        for icon, name, way in (("left", "Previous", -1), ("right", "Next", 1)):
            arrow = self.button(icon, name, lambda way=way: self.step.emit(way))
            arrow.setObjectName("arrow")
            arrow.setParent(self)
            arrow.setFixedSize(36, 36)
            self.arrows.append(arrow)

        self.play_button = self.button("play", "Play", self.toggle_play)
        self.clock = QLabel(objectName="muted")
        self.slider = SeekSlider()
        self.slider.sliderMoved.connect(self.seek)
        self.volume_button = self.button("volume", "Mute", self.toggle_sound)
        self.volume = SeekSlider()
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(80)
        self.volume.setValue(backend.CLIENT["media_volume"])
        self.volume.valueChanged.connect(self.change_volume)
        self.save_volume = QTimer(self)  # once you stop dragging, instead of at every step
        self.save_volume.setSingleShot(True)
        self.save_volume.setInterval(500)
        self.save_volume.timeout.connect(lambda: backend.set_client_setting("media_volume", self.volume.value()))
        self.bottom = QFrame(self, objectName="mediabar")
        row = QHBoxLayout(self.bottom)
        row.setContentsMargins(12, 0, 14, 0)
        row.setSpacing(10)
        row.addWidget(self.play_button)
        row.addWidget(self.slider, 1)
        row.addWidget(self.clock)
        row.addStretch()  # keeps the volume on the right when there's nothing else
        row.addWidget(self.volume_button)
        row.addWidget(self.volume)

        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.setInterval(self.HIDE_AFTER)
        self.idle.timeout.connect(self.hide_controls)
        self.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        """The picture goes between the bars, or behind them in full screen so it stays still when they hide."""
        width, height = self.width(), self.height()
        self.top.setGeometry(0, 0, width, HEADER)
        self.bottom.setGeometry(0, height - FOOTER, width, FOOTER)
        above, below = (0, 0) if self.full else (HEADER, 0 if self.bottom.isHidden() else FOOTER)
        self.stage.setGeometry(0, above, width, height - above - below)
        side = 56 if any(self.around) else 0  # so the arrows don't cover any text
        self.reader.setGeometry(side, HEADER, width - side * 2, height - HEADER)
        self.place_arrows()

    def button(self, icon, name, action):
        made = icon_button(icon, name)
        made.setFocusPolicy(Qt.NoFocus)
        made.clicked.connect(lambda: action())
        return made

    # What it shows

    def open(self, showing, title, details, before=False, after=False):
        """Gets ready for something new, which show_photo() or play() fills in."""
        self.stop()
        self.showing, self.kind = showing, None
        self.title.ensurePolished()
        self.title.setText(self.title.fontMetrics().elidedText(title, Qt.ElideMiddle, 520))
        self.about = details
        self.say(None)
        self.show_arrows(before, after)
        self.copy_button.hide()
        self.save_button.hide()
        self.reader.hide()
        self.text = ""
        self.stage.show_text("Loading…")
        if not self.isVisible():
            self.setGeometry(self.home.rect())
            self.show()
        self.raise_()
        self.show_controls()
        self.setFocus()  # so the keys work right away

    def open_screen(self, title):
        self.open(None, title, "Screen share")
        self.kind = "screen"
        self.stage.fill = True
        self.screen_sound = False

    def show_screen_sound(self):
        """It has sound, so there's a volume to choose."""
        if self.kind == "screen":
            self.screen_sound = True
            self.show_controls()

    def show_screen(self, image):
        """The next picture of someone's screen."""
        if self.kind != "screen":
            return
        if self.stage.image is None:
            self.stage.show_image(image)
        else:
            self.stage.next_image(image)

    def show_photo(self, image, can_save=True):
        self.kind = "photo"
        self.copy_button.setVisible(can_save)
        self.save_button.setVisible(can_save)
        self.stage.show_image(image)

    def read(self, text, name):
        """Returns what's shown, for coloring it."""
        self.kind, self.text = "text", text
        self.copy_button.show()
        self.save_button.show()
        lines = text.split("\n")
        if any(len(line) > MAX_LINE for line in lines):
            lines = [line if len(line) <= MAX_LINE else line[:MAX_LINE] + "…" for line in lines]
            self.say("Some lines are too long to show. Copy or save it to get everything.")
        shown = "\n".join(lines)
        self.stage.show_text("")
        self.reader.show_text(shown, extension(name) not in PROSE or name.lower() in CODE_NAMES)
        self.reader.show()
        for arrow in self.arrows:
            arrow.raise_()
        return shown

    def play(self, data, name):
        if self.media is None:
            self.make_media()
        self.kind = "video" if extension(name) in VIDEO else "audio"
        self.failed = False
        self.save_button.show()
        self.clock.setText("0:00 / 0:00")
        self.slider.setValue(0)
        self.show_controls()
        self.stage.show_text("" if self.kind == "video" else name, None if self.kind == "video" else "note")
        self.buffer = QBuffer(self)
        self.buffer.setData(data)
        self.buffer.open(QIODevice.ReadOnly)
        self.media.setSourceDevice(self.buffer, QUrl(f"media.{extension(name)}"))
        self.media.play()

    def show_failure(self, text):
        self.stage.show_text(text)

    def say(self, text, problem=False):
        """Replaces the line under the name for a few seconds, or puts it back."""
        self.details.setText(text or self.about)
        self.details.setStyleSheet(f"color: {RED};" if text and problem else "")
        if text:
            QTimer.singleShot(ERROR_SECONDS * 1000, lambda: self.details.text() == text and self.say(None))

    def say_about(self, details):
        """Changes the line under the name for good."""
        self.about = details
        self.say(None)

    def show_arrows(self, before, after):
        self.around = before, after
        self.show_controls()
        self.place_arrows()

    def place_arrows(self):
        y = self.stage.y() + (self.stage.height() - 36) // 2
        self.arrows[0].move(12, y)
        self.arrows[1].move(self.width() - 48, y)

    def finish(self):
        if not self.isVisible():
            return
        self.stop()
        self.set_full(False)
        self.stage.show_text("")
        self.reader.hide()
        self.reader.clear()
        self.text = ""
        self.showing = None
        self.hide()
        self.closed.emit()

    # Playing

    def make_media(self):
        self.sound = QAudioOutput(self)
        self.media = QMediaPlayer(self)
        self.media.setAudioOutput(self.sound)
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.show_frame)
        self.media.setVideoSink(self.sink)
        self.media.positionChanged.connect(self.show_position)
        self.media.durationChanged.connect(lambda length: self.slider.setRange(0, length))
        self.media.playbackStateChanged.connect(self.show_state)
        self.media.errorOccurred.connect(self.show_problem)
        self.change_volume(self.volume.value())
        self.save_volume.stop()

    def show_frame(self, frame):
        if self.kind == "video" and not self.failed:
            self.stage.show_frame(frame)

    def stop(self):
        self.stage.fill = False
        if self.kind == "screen":
            self.kind = None
            self.screen_left.emit()
        if self.buffer:
            # Forgotten first, so nothing it still sends gets drawn over whatever is next
            buffer, self.buffer, self.kind = self.buffer, None, None
            self.media.stop()
            self.media.setSource(QUrl())
            buffer.close()
            buffer.deleteLater()

    def playing(self):
        return bool(self.buffer) and self.media.playbackState() == QMediaPlayer.PlayingState

    def toggle_play(self):
        if self.buffer:
            self.media.pause() if self.playing() else self.media.play()

    def seek(self, position):
        if self.buffer:
            self.media.setPosition(max(0, min(position, self.media.duration())))

    def show_state(self, *_):
        self.play_button.setIcon(button_icon("pause" if self.playing() else "play"))
        self.play_button.setAccessibleName("Pause" if self.playing() else "Play")
        self.show_controls()

    def show_position(self, position):
        if not self.slider.isSliderDown():
            self.slider.setValue(position)

        def clock(seconds):
            hours, minutes = seconds // 3600, seconds // 60 % 60
            return f"{hours}:{minutes:02}:{seconds % 60:02}" if hours else f"{minutes}:{seconds % 60:02}"

        self.clock.setText(f"{clock(position // 1000)} / {clock(self.media.duration() // 1000)}")

    def show_problem(self, *_):
        if self.buffer:
            self.failed = True
            self.show_controls()
            self.stage.show_text("This can't be played here, but you can still save it")

    def change_volume(self, value):
        if self.media:
            self.sound.setMuted(value == 0)
            self.sound.setVolume((value / 100) ** 2)  # closer to how loud it sounds
        self.screen_volume.emit(self.loudness_now())
        self.volume_button.setIcon(button_icon("volume" if value else "volume-off"))
        self.volume_button.setAccessibleName("Mute" if value else "Unmute")
        if value:
            self.loudness = value
        self.save_volume.start()

    def loudness_now(self):
        """For a screen's sound, in percent."""
        return round(self.volume.value() ** 2 / 100)

    def toggle_sound(self):
        self.volume.setValue(0 if self.volume.value() else self.loudness)

    # Full screen

    def toggle_full(self):
        self.set_full(not self.full)

    def set_full(self, on):
        if on == self.full:
            return
        self.full = on
        if on:
            screen = self.home.window().screen()
            self.setParent(None, Qt.Window)  # only a window of its own can fill the screen
            self.setWindowTitle("Derek Chat")
            self.setGeometry(screen.geometry())
            self.showFullScreen()
            self.activateWindow()
        else:
            self.setParent(self.home, Qt.Widget)
            self.setGeometry(self.home.rect())
            self.show()
            self.raise_()
            self.home.window().activateWindow()
        self.full_button.setIcon(button_icon("shrink" if on else "expand"))
        self.full_button.setAccessibleName("Leave full screen" if on else "Full screen")
        self.stage.reset_zoom()
        self.show_controls()
        self.setFocus()

    def show_controls(self):
        self.top.show()
        for arrow, visible in zip(self.arrows, self.around):
            arrow.setVisible(visible)
        stream = self.kind == "screen"
        self.bottom.setVisible(self.screen_sound if stream else self.kind in ("video", "audio") and not self.failed)
        for control in (self.play_button, self.slider, self.clock):
            control.setHidden(stream)
        self.arrange()
        if self.stage.cursor().shape() == Qt.BlankCursor:
            self.stage.unsetCursor()
        self.idle.start()

    def hide_controls(self):
        """Only gets out of the way of a full screen video that's playing."""
        busy = self.slider.isSliderDown() or self.volume.isSliderDown() or self.top.underMouse() or self.bottom.underMouse()
        if self.full and (self.kind == "screen" or self.kind == "video" and self.playing()) and not busy:
            for control in (self.top, self.bottom, *self.arrows):
                control.hide()
            self.stage.setCursor(Qt.BlankCursor)
        elif busy:
            self.idle.start()

    # Mouse and keyboard

    def stage_clicked(self, on_picture):
        if self.kind == "video" and not self.failed:
            self.toggle_play()
        elif self.kind not in ("audio", "screen") and not on_picture:
            self.finish()

    def stage_double_clicked(self):
        if self.kind == "video" and not self.failed:
            self.toggle_play()  # undoes what the first click did
            self.toggle_full()

    def keyPressEvent(self, event):
        key, plays = event.key(), self.kind in ("video", "audio") and not self.failed
        loud = plays or self.kind == "screen" and self.screen_sound
        if key == Qt.Key_Escape:
            self.set_full(False) if self.full else self.finish()
        elif event.matches(QKeySequence.Copy) and not self.copy_button.isHidden():
            self.copy.emit()
        elif event.matches(QKeySequence.Save) and not self.save_button.isHidden():
            self.save.emit()
        elif key in (Qt.Key_Left, Qt.Key_Right):
            way = 1 if key == Qt.Key_Right else -1
            if plays:
                self.seek(self.media.position() + way * 5000)
            elif self.around[(way + 1) // 2]:
                self.step.emit(way)
        elif self.kind == "text" and self.read_key(event):
            pass
        elif key in (Qt.Key_Up, Qt.Key_Down) and loud:
            self.volume.setValue(self.volume.value() + (10 if key == Qt.Key_Up else -10))
        elif key == Qt.Key_Space and plays:
            self.toggle_play()
        elif key == Qt.Key_M and loud:
            self.toggle_sound()
        elif key == Qt.Key_F:
            self.toggle_full()
        elif key in (Qt.Key_Plus, Qt.Key_Equal):
            self.stage.set_zoom(self.stage.zoom * 1.25)
        elif key == Qt.Key_Minus:
            self.stage.set_zoom(self.stage.zoom / 1.25)
        elif key == Qt.Key_0:
            self.stage.set_zoom(1)
        else:
            return
        self.show_controls()

    def read_key(self, event):
        """Scrolls, resizes or selects text. Returns False if the key isn't for that."""
        key, bar = event.key(), self.reader.verticalScrollBar()
        sizes = {Qt.Key_Plus: self.reader.size_now + 1, Qt.Key_Equal: self.reader.size_now + 1,
                 Qt.Key_Minus: self.reader.size_now - 1, Qt.Key_0: 13}
        places = {Qt.Key_Up: bar.value() - 3, Qt.Key_Down: bar.value() + 3, Qt.Key_Home: 0, Qt.Key_End: bar.maximum(),
                  Qt.Key_PageUp: bar.value() - bar.pageStep(), Qt.Key_PageDown: bar.value() + bar.pageStep(),
                  Qt.Key_Space: bar.value() + bar.pageStep()}
        if event.matches(QKeySequence.SelectAll):
            self.reader.selectAll()
        elif key in sizes:
            self.reader.set_size(sizes[key])
        elif key in places:
            bar.setValue(places[key])
        else:
            return False
        return True

    def closeEvent(self, event):
        """Closing the full screen window closes the viewer, not the app."""
        if QApplication.instance().quitting:
            event.accept()
            return
        event.ignore()
        self.finish()
