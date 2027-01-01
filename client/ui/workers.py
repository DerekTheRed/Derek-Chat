"""Things that would freeze the window run in here instead."""
from concurrent.futures import ThreadPoolExecutor

WORKERS = ThreadPoolExecutor(max_workers=3)  # for photos, so the window never freezes
