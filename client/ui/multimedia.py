"""The parts of Qt that some Linux packages leave out. They're None if they aren't there."""
try:  # for playing videos and sound
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QSoundEffect, QVideoSink
except ImportError:
    QAudioOutput = QMediaPlayer = QSoundEffect = QVideoSink = None

try:  # for hearing about changes right away
    from PySide6.QtWebSockets import QWebSocket
except ImportError:
    QWebSocket = None
