"""Shows text files and code."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QSyntaxHighlighter, QTextOption
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QWidget

from ui.widgets import line, popup_menu


class Colors(QSyntaxHighlighter):
    """Puts the colors from color_code() on the text."""

    def __init__(self, document):
        super().__init__(document)
        self.lines = []

    def highlightBlock(self, text):
        number = self.currentBlock().blockNumber()
        for start, length, color in self.lines[number] if number < len(self.lines) else ():
            self.setFormat(start, length, QColor(color))


class LineNumbers(QWidget):
    """The strip beside code. The reader does all the work."""

    def __init__(self, reader):
        super().__init__(reader)
        self.reader = reader

    def paintEvent(self, event):
        self.reader.paint_numbers(event)


class Reader(QPlainTextEdit):
    """Shows a text file. Code gets line numbers, and long lines go off the side instead of wrapping."""
    copy_picked = Signal()  # from the right-click menu

    def __init__(self, parent):
        super().__init__(parent)
        self.code, self.room = False, 0  # the room is how wide the line numbers are
        self.numbers = LineNumbers(self)
        self.setObjectName("reader")
        self.setReadOnly(True)
        self.setFocusPolicy(Qt.NoFocus)  # the viewer handles the keys
        self.setFrameShape(QFrame.NoFrame)
        self.setUndoRedoEnabled(False)
        self.document().setDocumentMargin(12)
        self.colors = Colors(self.document())
        self.updateRequest.connect(self.scroll_numbers)
        self.set_size(13)
        self.hide()

    def show_text(self, text, code):
        self.code = code
        self.colors.lines = []
        self.setLineWrapMode(QPlainTextEdit.NoWrap if code else QPlainTextEdit.WidgetWidth)
        self.setWordWrapMode(QTextOption.NoWrap if code else QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setPlainText(text)  # never as HTML
        self.numbers.setVisible(code)
        self.make_room()

    def color(self, lines):
        self.colors.lines = lines
        self.colors.rehighlight()

    def set_size(self, size):
        self.size_now = max(8, min(32, size))
        self.setStyleSheet(f"font-size: {self.size_now}px;")
        self.ensurePolished()
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.make_room()

    def make_room(self):
        """Fits the strip to the longest line number."""
        digits = max(len(str(self.blockCount())), 2)
        self.room = self.fontMetrics().horizontalAdvance("0") * digits + 20 if self.code else 0
        self.setViewportMargins(self.room, 0, 0, 0)
        self.numbers.setGeometry(0, 0, self.room, self.height())
        self.numbers.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.numbers.setGeometry(0, 0, self.room, self.height())

    def scroll_numbers(self, area, moved):
        if moved:
            self.numbers.scroll(0, moved)
        else:
            self.numbers.update(0, area.y(), self.numbers.width(), area.height())

    def paint_numbers(self, event):
        p = QPainter(self.numbers)
        p.fillRect(event.rect(), Qt.black)
        p.setFont(self.font())
        p.setPen(QColor("#5a5a5a"))
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid() and top <= event.rect().bottom():
            height = self.blockBoundingRect(block).height()
            if block.isVisible() and top + height >= event.rect().top():
                # The first and last lines have the document's margin around them, so this uses the line itself
                line = block.layout().lineAt(0)
                p.drawText(QRectF(0, top + (line.y() if line.isValid() else 0), self.room - 8, self.fontMetrics().height()),
                           Qt.AlignRight, str(block.blockNumber() + 1))
            block, top = block.next(), top + height
        p.end()

    def selected(self):
        return self.textCursor().selectedText().replace("\u2029", "\n").replace("\u2028", "\n")

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.set_size(self.size_now + (1 if event.angleDelta().y() > 0 else -1))
        else:
            super().wheelEvent(event)

    def contextMenuEvent(self, event):
        if popup_menu(self, event.globalPos(), ["Copy"]):
            self.copy_picked.emit()
