"""Where things are."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"  # the icon, sounds, fonts and animation
LIBRARIES = ROOT / "libraries"  # an opus.dll can go here, see media/opus.py
