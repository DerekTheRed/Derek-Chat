"""Everything that isn't about how the app looks: the server, encryption, and what's saved on this computer.
The rest of the app only uses what's listed here."""
from . import state
from .accounts import (
    change_password, change_username, delete_account, device_name, get_devices, is_blocked, log_out_device,
    login, logout, reset_token, resume_session, set_away, set_blocked, set_privacy, set_push_token, signup,
)
from .attachments import load_image, send_file, send_image
from .calls import call_secret, decline_call, send_call_line, start_call
from .chats import accept, active_label, add_key, decline, delete_chat, encryption_key, invite, OLD_CHAT, sync
from .groups import add_to_group, create_group, leave_group, remove_from_group
from .messages import delete_message, edit_message, get_messages, send_message
from .network import set_server
from .pictures import person_picture, picture, picture_version, set_group_picture, set_picture
from .reactions import react, reaction_events
from .receipts import mark_read, receipt
from .safety import safety_number, set_verified, verification, warning
from .settings import (
    call_volume, mute, mute_label, muted_until, pin_place, set_call_volumes, set_client_setting, set_pinned,
    unmute,
)
from .storage import DATA, extension, safe_name, write_private
from .times import last_seen_label
from .typists import heard_typing, typing_messages, typing_news
from .vault import account_key, key_synced, new_account_key, set_key_synced, unlock_account


def __getattr__(name):
    """Things that change, like backend.TOKEN, are read from state.py each time, so they're never out of date."""
    return getattr(state, name)
