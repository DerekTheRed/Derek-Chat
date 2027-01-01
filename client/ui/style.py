"""Every color and size, so the whole app matches."""
import sys

from PySide6.QtGui import QFont, QFontDatabase

from paths import ASSETS

BLUE = "#3b82f6"
FONT = "JetBrains Mono"
EMOJI_FONT = "Noto Color Emoji"  # in the assets folder
# Before version 6.9, Qt could only draw this font on Linux. Elsewhere, older ones use the system's emojis
OWN_EMOJIS = sys.platform.startswith("linux") or hasattr(QFontDatabase, "setApplicationEmojiFontFamilies")
FONTS = f'"{FONT}", "{EMOJI_FONT}"' if OWN_EMOJIS else f'"{FONT}"'
FOOTER = 56  # the bar under the chats, level with the message box
HEADER = 54  # the same height as a chat in the sidebar. Both top bars use this, so their dividers line up
SIDEBAR = 260  # width of the left side, on the login page too
ERROR_SECONDS = 4  # how long problems stay above the message box
# Every color and size comes from here, so the whole app matches.
# Boxes that hold things have 12px corners, and things you press or type in have 8px
SURFACE, RAISED, BORDER = "#171717", "#1f1f1f", "#2a2a2a"
MUTED, RED = "#7d7d7d", "#f87171"
PAGE_WIDTH = 340
STYLE = f"""
QWidget {{ background: #000; color: #ededed; font-family: {FONTS}, monospace; font-size: 13px; selection-background-color: {BLUE}; selection-color: #fff; }}
QFrame#sidebar, QFrame#sidebar QWidget {{ background: #0b0b0b; }}
QFrame#panel, QFrame#panel QWidget#box, QFrame#panel QLabel, QFrame#panel QCheckBox {{ background: #0b0b0b; }}
QLabel#title {{ font-size: 15px; font-weight: 700; }}
QLabel#me {{ font-size: 13px; font-weight: 700; color: #fff; }}
QLabel#heading {{ font-size: 22px; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; font-size: 11px; }}
QLabel#error {{ color: {RED}; font-size: 11px; }}
QLabel#safety {{ font-size: 17px; font-weight: 700; }}
QLabel#event {{ color: {MUTED}; font-size: 11px; background: transparent; padding: 7px 12px; }}
QLabel#sender {{ color: #7fb0ff; font-size: 11px; font-weight: 600; padding: 4px 2px 1px 2px; }}
QLabel#quote {{ color: {MUTED}; font-size: 11px; border-left: 2px solid {BLUE}; padding: 2px 8px; margin-top: 4px; }}
QLabel#quote:hover {{ color: #ededed; }}
QFrame#reply {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
QFrame#reply QLabel {{ background: transparent; }}
QLabel#time {{ color: {MUTED}; font-size: 10px; padding: 1px 2px 10px 2px; }}
QFrame#line, QFrame#sidebar QFrame#line {{ background: {RAISED}; }}

QFrame#sidebar QLineEdit, QLineEdit {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 0 12px; min-height: 34px; }}
QLineEdit:focus {{ border-color: {BLUE}; }}

QListWidget {{ border: none; outline: none; }}

QPushButton#send, QPushButton#quiet, QPushButton#danger {{ border: 1px solid transparent; border-radius: 8px; padding: 0 12px; min-height: 34px; font-weight: 600; }}
QPushButton#send {{ background: {BLUE}; color: #fff; }}
QPushButton#send:hover {{ background: #2563eb; }}
QPushButton#quiet {{ background: {RAISED}; }}
QPushButton#quiet:hover {{ background: {BORDER}; }}
QPushButton#danger {{ background: #1f1315; color: {RED}; border-color: #3f1d22; }}
QPushButton#danger:hover {{ background: #2d171a; }}
QPushButton#dropdown {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 0 30px 0 12px; min-height: 34px; text-align: left; }}
QPushButton#dropdown:hover, QPushButton#dropdown:focus {{ border-color: {BLUE}; }}
QPushButton#square {{ background: {BLUE}; border: none; border-radius: 8px; }}
QPushButton#square:hover {{ background: #2563eb; }}
QLabel#counter {{ background: transparent; font-size: 11px; }}
QPushButton#photo {{ background: transparent; border: none; }}
QPushButton#icon {{ background: transparent; border: none; border-radius: 8px; }}
QPushButton#icon:hover {{ background: {BORDER}; }}
QPushButton#link {{ background: transparent; border: none; color: {BLUE}; padding: 8px; }}

QCheckBox {{ color: #b4b4b4; spacing: 8px; }}
QCheckBox:disabled {{ color: #5a5a5a; }}
QCheckBox::indicator:checked:disabled {{ background: #1d3f7a; border-color: #1d3f7a; }}
QFrame#device QCheckBox {{ background: transparent; }}
QFrame#device QLabel#value {{ color: {MUTED}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 4px; }}
QCheckBox::indicator:checked {{ background: {BLUE}; border-color: {BLUE}; }}

QTextEdit#message {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 0; }}
QTextEdit#message:focus {{ border-color: {BLUE}; }}
QTextEdit#theirs, QTextEdit#mine {{ border: none; padding: 7px 12px; border-radius: 12px; }}
QTextEdit#theirs {{ background: {SURFACE}; }}
QTextEdit#mine {{ background: #0f2347; border: 1px solid #1d3f7a; }}

QMenu {{ background: {SURFACE}; border: 1px solid {BORDER}; padding: 5px; }}
QMenu#popup {{ border-radius: 12px; }}
QPushButton#option, QPushButton#riskyoption {{ background: transparent; border: none; border-radius: 8px; padding: 0 14px 0 10px; min-height: 30px; min-width: 110px; text-align: left; }}
QPushButton#option:hover, QPushButton#option:focus {{ background: {BORDER}; }}
QPushButton#riskyoption {{ color: {RED}; }}
QPushButton#riskyoption:hover, QPushButton#riskyoption:focus {{ background: #2d171a; }}
QMenu::item {{ background: transparent; padding: 7px 28px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {BORDER}; }}
QMenu::item:disabled {{ color: #5a5a5a; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}

QFrame#device {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#device QLabel {{ background: transparent; }}
QFrame#device QLabel#about {{ color: #b4b4b4; font-size: 12px; }}
QFrame#device QLabel#title {{ font-size: 13px; }}
QLabel#picture {{ background: {SURFACE}; border-radius: 12px; color: {MUTED}; font-size: 11px; }}
QPushButton#reaction, QPushButton#myreaction {{ background: transparent; border: none; border-radius: 6px; padding: 1px 3px; font-size: 16px; color: #8a8a8a; }}
QPushButton#myreaction {{ color: #7fb0ff; }}
QPushButton#reaction:hover, QPushButton#myreaction:hover {{ background: {RAISED}; }}
QFrame#card QListWidget {{ background: transparent; font-size: 22px; }}
QFrame#card QListWidget::item {{ border-radius: 8px; }}
QFrame#card QListWidget::item:hover, QFrame#card QListWidget::item:selected {{ background: {BORDER}; }}
QLabel#file {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; padding: 0 14px; }}
QLabel#file:hover {{ border-color: {BLUE}; }}
QFrame#device QSlider {{ background: transparent; min-height: 18px; }}
QFrame#viewer QSlider {{ background: transparent; min-height: 18px; }}
QFrame#viewer {{ background: #000; }}
QFrame#mediabar {{ background: rgba(0, 0, 0, 170); }}
QFrame#mediabar QLabel {{ background: transparent; }}
QPlainTextEdit#reader {{ background: #000; border: none; }}
QPushButton#arrow {{ background: rgba(30, 30, 30, 200); border: none; border-radius: 18px; }}
QPushButton#arrow:hover {{ background: {BORDER}; }}
QSlider::groove:horizontal {{ background: {BORDER}; height: 4px; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {BLUE}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: #ededed; width: 12px; margin: -4px 0; border-radius: 6px; }}
QFrame#shade {{ background: rgba(0, 0, 0, 170); }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#card QLabel, QFrame#card QCheckBox {{ background: transparent; }}

QScrollArea {{ border: none; }}
QScrollBar:vertical {{ width: 6px; }}
QPlainTextEdit#reader QScrollBar:horizontal {{ height: 6px; }}
QPlainTextEdit#reader QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 3px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
"""
ICON = ASSETS / "icon.png"


def sidebar_font():
    font = QFont(FONT)
    if OWN_EMOJIS:
        font.setFamilies([FONT, EMOJI_FONT])
    return font
