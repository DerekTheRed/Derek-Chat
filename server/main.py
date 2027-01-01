"""The server. Start it with "uvicorn main:app". Its settings are in config.py."""
import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from config import CAN_CALL, FILE_DAYS, MAX_FILE_TEXT, PROTOCOL, VERSION
from database import check_database, get_server_id, init_database, shrink
from models.messages import delete_old_files
from models.sessions import get_token_user
from routes import accounts, calls, chats, groups, messages, updates, vault
from services import live, push
from services.limits import BodyLimit, MAX_BODY, TooMany

check_database()


async def clean_up():
    """Every hour, deletes old files and gives unused space back to the disk."""
    while True:
        try:
            deleted = await asyncio.to_thread(delete_old_files, FILE_DAYS)
            if deleted:
                print(f"Deleted {deleted} files older than {FILE_DAYS} days")
            await asyncio.to_thread(shrink)
        except sqlite3.Error as error:
            print(f"Couldn't clean up, trying again in an hour: {error}")
        await asyncio.sleep(3600)


class NoCallLogs(logging.Filter):
    """Keeps calls, and when people have the app open, out of what the server prints."""

    def filter(self, record):
        text = record.getMessage()
        return "/call" not in text and "/live" not in text and text not in ("connection open", "connection closed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    for name in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(name).addFilter(NoCallLogs())
    print(f"Derek Chat server version {VERSION} (protocol {PROTOCOL})", flush=True)
    live.start()
    init_database()
    print("Instant notifications on Android are on" if push.available() else
          "Instant notifications on Android are off, because there's no working firebase.json. See android/README.md", flush=True)
    if not CAN_CALL:
        print('Calls are off. To turn them on, run "pip install websockets" and restart the server.')
    cleaning = asyncio.create_task(clean_up())
    yield
    cleaning.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(BodyLimit, max_file=MAX_FILE_TEXT + MAX_BODY, logged_in=get_token_user)
for routes in (accounts, calls, chats, groups, messages, updates, vault):
    app.include_router(routes.router)


@app.exception_handler(ValueError)
def refused(request, error):
    """An entry for a group's history that wasn't right. Most likely someone else added one first."""
    return JSONResponse({"detail": "The group just changed. Try again."}, status_code=409)


@app.exception_handler(OverflowError)
def too_big(request, error):
    """A number that the database has no room for."""
    return JSONResponse({"detail": "Bad data"}, status_code=400)


@app.exception_handler(TooMany)
def too_many(request, error):
    return JSONResponse({"detail": "Too many attempts. Try again later."}, status_code=429)


@app.get("/")
def home():
    return {"status": "Derek Chat server is running", "server_id": get_server_id(), "protocol": PROTOCOL}
