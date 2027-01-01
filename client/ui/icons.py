"""The symbols on buttons and menus. They're drawn here, so they're crisp and match with any font."""
import math
from functools import lru_cache

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QPushButton

from ui.style import sidebar_font


def draw_lines(painter, start, *points):
    path = QPainterPath()
    path.moveTo(*start)
    for point in points:
        path.lineTo(*point)
    painter.drawPath(path)


def emoji_icon(emoji):
    pix = QPixmap(72, 72)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    font = sidebar_font()
    font.setPixelSize(54)
    p.setFont(font)
    p.setPen(QColor("#ffffff"))
    p.drawText(pix.rect(), Qt.AlignCenter, emoji)
    p.end()
    return QIcon(pix)


@lru_cache(maxsize=None)
def button_icon(kind, color="#d4d4d4"):
    """Draws the symbols on buttons and menus, so they're crisp and match with any font."""
    pix = QPixmap(72, 72)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.translate(36, 36)
    if kind == "plus":
        p.drawLine(-20, 0, 20, 0)
        p.drawLine(0, -20, 0, 20)
    elif kind == "clip":  # a paperclip
        p.rotate(40)
        path = QPainterPath()
        path.moveTo(12, -10)
        path.lineTo(12, 14)
        path.arcTo(-12, 2, 24, 24, 0, -180)
        path.lineTo(-12, -16)
        path.arcTo(-12, -24, 16, 16, 180, -180)
        path.lineTo(4, 10)
        path.arcTo(-4, 6, 8, 8, 0, -180)
        path.lineTo(-4, -8)
        p.drawPath(path)
    elif kind == "people":  # one in front, and part of another behind
        p.drawEllipse(-19, -24, 21, 21)
        path = QPainterPath()
        path.moveTo(-28, 24)
        path.arcTo(-28, 5, 39, 38, 180, -180)
        p.drawPath(path)
        p.drawArc(4, -24, 21, 21, 95 * 16, -190 * 16)
        path = QPainterPath()
        path.moveTo(19, 7)
        path.arcTo(-9, 5, 38, 38, 60, -60)
        p.drawPath(path)
    elif kind == "pin":
        p.rotate(35)
        p.drawLine(-13, -27, 13, -27)
        draw_lines(p, (-8, -27), (-8, -8), (-17, 5), (17, 5), (8, -8), (8, -27))
        p.drawLine(0, 5, 0, 28)
    elif kind == "notice":  # a megaphone
        draw_lines(p, (-26, -9), (-26, 9), (-8, 9), (22, 23), (22, -23), (-8, -9), (-26, -9))
        draw_lines(p, (-18, 9), (-14, 25), (-5, 25), (-8, 9))
    elif kind == "down":  # the arrow on a dropdown
        draw_lines(p, (-16, -8), (0, 9), (16, -8))
    elif kind == "muted":  # a bell with a line through it
        path = QPainterPath()
        path.moveTo(-22, 14)
        path.lineTo(-16, 5)
        path.lineTo(-16, -8)
        path.arcTo(-16, -24, 32, 32, 180, -180)
        path.lineTo(16, 5)
        path.lineTo(22, 14)
        path.lineTo(-22, 14)
        p.drawPath(path)
        p.drawLine(-5, 24, 5, 24)
        p.drawLine(-27, -27, 27, 27)
    elif kind == "blocked":  # a crossed out circle
        p.drawEllipse(-25, -25, 50, 50)
        p.drawLine(-17, -17, 17, 17)
    elif kind == "lock":  # a padlock
        p.drawRoundedRect(-21, -4, 42, 31, 6, 6)
        path = QPainterPath()
        path.moveTo(-12, -4)
        path.lineTo(-12, -14)
        path.arcTo(-12, -26, 24, 24, 180, -180)
        path.lineTo(12, -4)
        p.drawPath(path)
        p.drawLine(0, 8, 0, 14)
    elif kind == "unlock":  # a padlock with its loop swung open
        p.drawRoundedRect(-21, 0, 42, 27, 6, 6)
        path = QPainterPath()
        path.moveTo(-12, 0)
        path.lineTo(-12, -15)
        path.arcTo(-12, -27, 24, 24, 180, -165)
        p.drawPath(path)
        p.drawLine(0, 11, 0, 16)
    elif kind == "smile":
        p.drawEllipse(-26, -26, 52, 52)
        p.drawLine(-9, -8, -9, -6)
        p.drawLine(9, -8, 9, -6)
        p.drawArc(-14, -14, 28, 28, 205 * 16, 130 * 16)
    elif kind == "reply":  # an arrow turning back
        draw_lines(p, (-7, -21), (-25, -4), (-7, 13))
        path = QPainterPath()
        path.moveTo(-25, -4)
        path.lineTo(6, -4)
        path.arcTo(-12, -4, 36, 36, 90, -90)
        path.lineTo(24, 22)
        p.drawPath(path)
    elif kind == "send":  # a paper plane
        p.setBrush(QColor(color))
        draw_lines(p, (-23, -24), (28, 0), (-23, 24), (-16, 8), (10, 0), (-16, -8), (-23, -24))
    elif kind == "phone":  # a handset. The second half of its outline mirrors the first
        path = QPainterPath()
        path.moveTo(-20, -26)
        path.lineTo(-13, -26)
        path.cubicTo(-9, -26, -8, -24, -7, -21)
        path.lineTo(-4, -13)
        path.cubicTo(-3, -10, -4, -8, -6, -6)
        path.lineTo(-11, -2)
        path.cubicTo(-7, 5, -5, 7, 2, 11)
        path.lineTo(6, 6)
        path.cubicTo(8, 4, 10, 3, 13, 4)
        path.lineTo(21, 7)
        path.cubicTo(24, 8, 26, 9, 26, 13)
        path.lineTo(26, 20)
        path.cubicTo(26, 24, 24, 26, 20, 26)
        path.cubicTo(-5, 25, -25, 5, -26, -20)
        path.cubicTo(-26, -24, -24, -26, -20, -26)
        p.drawPath(path)
    elif kind in ("left", "right"):
        side = -1 if kind == "left" else 1
        draw_lines(p, (-8 * side, -20), (12 * side, 0), (-8 * side, 20))
    elif kind == "play":
        p.setBrush(QColor(color))
        draw_lines(p, (-14, -22), (22, 0), (-14, 22), (-14, -22))
    elif kind == "pause":
        p.drawLine(-11, -20, -11, 20)
        p.drawLine(11, -20, 11, 20)
    elif kind in ("volume", "volume-off"):  # a speaker, with sound coming out or a cross
        draw_lines(p, (-27, -9), (-15, -9), (0, -22), (0, 22), (-15, 9), (-27, 9), (-27, -9))
        if kind == "volume":
            p.drawArc(-7, -10, 20, 20, 50 * 16, -100 * 16)
            p.drawArc(-15, -22, 44, 44, 50 * 16, -100 * 16)
        else:
            p.drawLine(12, -8, 28, 8)
            p.drawLine(12, 8, 28, -8)
    elif kind in ("expand", "shrink"):  # corners pointing out or in
        for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            if kind == "expand":
                draw_lines(p, (24 * x, 8 * y), (24 * x, 24 * y), (8 * x, 24 * y))
            else:
                draw_lines(p, (9 * x, 25 * y), (9 * x, 9 * y), (25 * x, 9 * y))
    elif kind == "note":  # a musical note
        p.drawEllipse(-23, 8, 17, 17)
        p.drawEllipse(9, 2, 17, 17)
        draw_lines(p, (-6, 16), (-6, -18), (26, -25), (26, 10))
    elif kind == "help":  # a question mark in a circle
        p.drawEllipse(-28, -28, 56, 56)
        path = QPainterPath()
        path.moveTo(-8, -7)
        path.arcTo(-8, -16, 16, 16, 170, -215)
        path.cubicTo(2, 1, 0, 2, 0, 5)
        p.drawPath(path)
        p.drawLine(0, 14, 0, 15)
    elif kind == "check":
        draw_lines(p, (-22, 2), (-7, 17), (22, -14))
    elif kind == "close":
        p.drawLine(-16, -16, 16, 16)
        p.drawLine(-16, 16, 16, -16)
    elif kind == "copy":  # one sheet in front of another
        p.drawRoundedRect(-12, -12, 38, 38, 6, 6)
        draw_lines(p, (-20, 12), (-26, 12), (-26, -26), (12, -26), (12, -20))
    elif kind == "pencil":
        p.rotate(45)
        draw_lines(p, (-8, -28), (8, -28), (8, 14), (0, 28), (-8, 14), (-8, -28))
        p.drawLine(-8, -16, 8, -16)
    elif kind == "bin":
        p.drawLine(-25, -17, 25, -17)
        draw_lines(p, (-9, -17), (-9, -26), (9, -26), (9, -17))
        draw_lines(p, (-19, -17), (-16, 27), (16, 27), (19, -17))
        p.drawLine(-6, -4, -6, 14)
        p.drawLine(6, -4, 6, 14)
    elif kind == "save":  # an arrow into a tray
        p.drawLine(0, -26, 0, 10)
        draw_lines(p, (-13, -3), (0, 10), (13, -3))
        draw_lines(p, (-25, 12), (-25, 26), (25, 26), (25, 12))
    elif kind == "dots":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#d4d4d4"))
        for x in (-22, 0, 22):
            p.drawEllipse(x - 6, -6, 12, 12)
    else:  # gear
        points = []
        for tooth in range(6):  # each one is a little narrower at the tip
            for turn, reach in ((-21, 20), (-12, 28), (12, 28), (21, 20)):
                angle = math.radians(tooth * 60 + 30 + turn)
                points.append((reach * math.cos(angle), reach * math.sin(angle)))
        draw_lines(p, *points, points[0])
        p.drawEllipse(-8, -8, 16, 16)
    p.end()
    return QIcon(pix)


def icon_button(kind, name):
    button = QPushButton(objectName="icon")
    button.setFixedSize(30, 30)
    button.setIcon(button_icon(kind))
    button.setIconSize(QSize(16, 16))
    button.setAccessibleName(name)  # for screen readers
    button.setCursor(Qt.PointingHandCursor)
    return button


def draw_check(p, box):
    """The white check mark, in the middle of a check box."""
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#ffffff"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.translate(box.x() + box.width() / 2, box.y() + box.height() / 2)
    draw_lines(p, (-3.5, 0.2), (-1.2, 2.6), (3.6, -2.6))
