"""Where to reach phones while the app is closed. Google gives each phone a token for that."""
from database import reading, writing
from models.sessions import hash_token


def set_push_token(token, push_token):
    """token is the one from logging in, so this goes away when that device is logged out. None turns it off."""
    with writing() as conn:
        session = conn.execute("SELECT id FROM sessions WHERE token_hash = ?", (hash_token(token),)).fetchone()
        if session is None:
            return
        conn.execute("DELETE FROM push_tokens WHERE session_id = ? OR token = ?", (session[0], push_token))
        if push_token:
            conn.execute("INSERT INTO push_tokens VALUES (?, ?)", (session[0], push_token))


def get_push_tokens(user_ids):
    with reading() as conn:
        return [row[0] for user_id in user_ids for row in conn.execute(
            "SELECT token FROM push_tokens JOIN sessions ON sessions.id = session_id WHERE user_id = ?", (user_id,))]


def forget_push_token(push_token):
    with writing() as conn:
        conn.execute("DELETE FROM push_tokens WHERE token = ?", (push_token,))
