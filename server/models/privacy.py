"""Privacy settings."""
from database import reading, writing


def get_privacy(user_id):
    with reading() as conn:
        row = conn.execute("SELECT read_receipts, show_online, allow_invites FROM privacy WHERE user_id = ?",
                           (user_id,)).fetchone() or (1, 1, 1)
    return dict(zip(("read_receipts", "show_online", "allow_invites"), map(bool, row)))


def set_privacy(user_id, read_receipts=None, show_online=None, allow_invites=None):
    """Changes only the settings that aren't None."""
    with writing() as conn:
        conn.execute("INSERT OR IGNORE INTO privacy (user_id) VALUES (?)", (user_id,))
        conn.execute("""UPDATE privacy SET read_receipts = COALESCE(?, read_receipts),
                        show_online = COALESCE(?, show_online),
                        allow_invites = COALESCE(?, allow_invites) WHERE user_id = ?""",
                     (read_receipts, show_online, allow_invites, user_id))
