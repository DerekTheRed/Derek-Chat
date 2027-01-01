"""The message box, and the bubbles that messages are in."""
import math
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetricsF, QImage, QKeySequence, QPixmap, QTextCursor, QTextOption
from PySide6.QtWidgets import QApplication, QLabel, QTextEdit

from backend import safe_name
from ui.style import MUTED, RED
from ui.widgets import line


class MessageInput(QTextEdit):
    """The message box. Enter sends and Shift+Enter starts a new line. It's as tall as other text
    boxes until there's more than one line, then grows up to five of them.
    Counts characters on its left once you're getting close to the limit."""
    returnPressed = Signal()
    pasted = Signal(object)  # a list of (path or image, name) to send
    resized = Signal()  # when its height changes
    HEIGHT, LINES = 36, 5

    def __init__(self, placeholder):
        super().__init__()
        self.setObjectName("message")
        self.limit = 0  # 0 until it's set
        self.margins = None
        self.counter = QLabel(self, objectName="counter")
        self.counter.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.counter.hide()
        self.setPlaceholderText(placeholder)
        self.setAcceptRichText(False)
        self.setTabChangesFocus(True)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        self.setFixedHeight(self.HEIGHT)
        self.textChanged.connect(self.count)
        self.document().documentLayout().documentSizeChanged.connect(lambda _: self.fit())

    # The same names as a one-line text box has
    def text(self):
        return self.toPlainText()

    def setText(self, text):
        self.setPlainText(text)  # never as HTML
        self.moveCursor(QTextCursor.End)

    def maxLength(self):
        return self.limit

    def setMaxLength(self, limit):
        self.limit = limit
        self.count()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if event.modifiers() & Qt.ShiftModifier:
                self.insertPlainText("\n")
                self.ensureCursorVisible()
            else:
                self.returnPressed.emit()
        elif event.matches(QKeySequence.Copy) or event.matches(QKeySequence.Cut):
            cursor = self.textCursor()  # just the text, without the app's font and colors
            if cursor.hasSelection():
                QApplication.clipboard().setText(cursor.selectedText().replace("\u2029", "\n"))
                if event.matches(QKeySequence.Cut):
                    cursor.removeSelectedText()
        else:
            super().keyPressEvent(event)

    @staticmethod
    def media(source):
        """The files or picture in something you're pasting or dropping, as a list of (path or image, name)."""
        paths = [url.toLocalFile() for url in source.urls() if url.isLocalFile()]
        files = [(path, safe_name(path)) for path in paths if Path(path).is_file()]
        if files:
            return files
        # Things like spreadsheets copy a picture of their text, which isn't what you want. Browsers can add an image's address
        if source.hasImage() and re.fullmatch(r"([a-z]+://\S*)?", source.text().strip()):
            image = source.imageData()
            image = image.toImage() if isinstance(image, QPixmap) else image
            if isinstance(image, QImage) and not image.isNull():
                return [(image, "pasted.png")]
        return []

    def canInsertFromMimeData(self, source):
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        files = self.media(source)
        if files:
            self.pasted.emit(files)
        else:
            super().insertFromMimeData(source)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.count()

    def count(self):
        data = self.text().encode("utf-16-le", "surrogatepass")  # two bytes for each character, as Qt counts
        used = len(data) // 2
        if self.limit and used > self.limit:  # cut what was just typed or pasted, not the end
            cursor = self.textCursor()
            end = cursor.position() if cursor.position() >= used - self.limit else used
            start = end - (used - self.limit)
            if start and 0xDC <= data[start * 2 + 1] < 0xE0:
                start -= 1  # don't leave half an emoji
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()  # which runs this again
            return
        close = bool(self.limit) and used >= self.limit * 3 / 4
        if close:
            self.counter.setText(f"{used}/{self.limit}")
            self.counter.setStyleSheet(f"color: {RED if used >= self.limit else MUTED};")
            self.counter.adjustSize()
        self.counter.setVisible(close)
        self.fit()

    def fit(self):
        """Sets the height for the number of lines, with one line exactly in the middle."""
        document = self.document()
        tall = math.ceil(document.size().height())
        lines, block = 0, document.begin()
        while block.isValid():
            lines += max(block.layout().lineCount(), 1)
            block = block.next()
        line = math.ceil(QFontMetricsF(document.defaultFont()).lineSpacing())
        space = max((self.HEIGHT - 2 - line) // 2, 0)  # above and below. The border takes the other 2px
        if lines <= 1:
            height, space = self.HEIGHT, max((self.HEIGHT - 2 - tall) // 2, 0)
        else:
            height = max(min(tall, line * self.LINES) + space * 2 + 2, self.HEIGHT)
        left = 12 + (self.counter.width() + 8 if not self.counter.isHidden() else 0)
        if self.margins != (left, space):  # setting them lays out the text again
            self.margins = left, space
            self.setViewportMargins(left, space, 12, space)
            self.fit()  # with how it wraps now
            return
        if self.height() != height:
            self.setFixedHeight(height)
            self.resized.emit()
        self.counter.move(12, self.height() - (self.HEIGHT + self.counter.height()) // 2)


class TextBubble(QTextEdit):
    """A text message. A plain label can only wrap at spaces, which cuts off links and other long
    words. Double clicking reacts instead of selecting a word. Dragging still selects."""
    double_clicked = Signal()

    def __init__(self, name):
        super().__init__(objectName=name)
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)

    def show_text(self, text):
        """Fits the bubble around its text."""
        self.ensurePolished()
        self.document().setDefaultFont(self.font())
        self.setPlainText(text)  # never render messages as HTML
        sides, ends = 12 * 2 + 2, 7 * 2 + 2  # the padding and border in STYLE
        # Measured on a copy, because the real one keeps changing to fit the widget
        copy = self.document().clone()
        copy.setTextWidth(-1)
        width = min(math.ceil(copy.idealWidth()) + 2, 360 - sides)
        copy.setTextWidth(width)
        self.setFixedSize(width + sides, math.ceil(copy.size().height()) + ends)
        copy.deleteLater()

    def selectedText(self):
        return self.textCursor().selectedText().replace("\u2029", "\n")

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):  # just the text, without the app's font and colors
            if self.selectedText():
                QApplication.clipboard().setText(self.selectedText())
        else:
            super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()

    def wheelEvent(self, event):
        event.ignore()  # so the chat scrolls
