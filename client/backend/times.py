"""Turning the server's times into text."""
from datetime import datetime, timezone


def how_long_ago(when, recent, now):
    """`now` if it was within `recent` seconds, otherwise like "Last active 5 minutes ago"."""
    seconds = (datetime.now(timezone.utc) - to_local(when)).total_seconds()
    if seconds < recent:
        return now
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = int(seconds // size)
            return f"Last active {count} {unit}{'' if count == 1 else 's'} ago"
    return "Last active 1 minute ago"


def to_local(created_at):
    return datetime.fromisoformat(created_at).replace(tzinfo=timezone.utc).astimezone()


def clock(created_at):
    return to_local(created_at).strftime("%H:%M")


def last_seen_label(created_at):
    """The time if it was today, "Yesterday", or the date."""
    when = to_local(created_at)
    days = (datetime.now().date() - when.date()).days
    if days == 0:
        return when.strftime("%H:%M")
    if days == 1:
        return "Yesterday"
    return f"{when:%b} {when.day}" if days < 365 else when.strftime("%Y-%m-%d")
