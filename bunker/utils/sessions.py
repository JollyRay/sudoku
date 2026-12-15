"""Server-side session membership shared by HTTP entry and Channels."""

from importlib import import_module

from django.conf import settings
from django.contrib.sessions.backends.base import UpdateError
from django.contrib.sessions.models import Session
from django.db import transaction

from bunker.utils.commands import uuid_value
from bunker.utils.exceptions import RoomError
from bunker.utils.state import room_code


def _session(session_key: str):
    if not session_key:
        raise RoomError("FORBIDDEN", "Сначала войдите в лобби через форму.")
    if settings.SESSION_ENGINE == "django.contrib.sessions.backends.signed_cookies":
        raise RoomError("SERVICE_UNAVAILABLE", "Для лобби требуется серверное хранилище сессий.")
    return import_module(settings.SESSION_ENGINE).SessionStore(session_key=session_key)


def load_membership(session_key: str, code: str) -> dict:
    """Reload the persisted session instead of trusting cookies or a stale scope."""
    session = _session(session_key)
    if session.get("bunker_room_code") != room_code(code):
        raise RoomError("FORBIDDEN", "Войдите в эту комнату через форму.")
    try:
        return {
            "player_id": uuid_value(session.get("bunker_player_id")),
            "entry_id": uuid_value(session.get("bunker_entry_id")),
            "nick": session["bunker_nick"],
            "instance_id": session.get("bunker_room_instance_id"),
        }
    except (KeyError, RoomError) as exc:
        raise RoomError("FORBIDDEN", "Сессия входа устарела. Войдите заново.") from exc


@transaction.atomic
def bind_instance(session_key: str, code: str, membership: dict, instance_id: str) -> None:
    """Persist reconnect identity without overwriting a newer HTTP room selection."""
    if settings.SESSION_ENGINE in {"django.contrib.sessions.backends.db", "django.contrib.sessions.backends.cached_db"}:
        # Serialize comparison and save with concurrent HTTP session updates.
        if not Session.objects.select_for_update().filter(session_key=session_key).exists():
            raise RoomError("FORBIDDEN", "Сессия больше не существует. Войдите заново.")
    session = _session(session_key)
    if (
        session.get("bunker_room_code") != code
        or session.get("bunker_entry_id") != membership["entry_id"]
        or session.get("bunker_player_id") != membership["player_id"]
    ):
        raise RoomError("FORBIDDEN", "Сессия входа изменилась. Подключитесь заново.")
    stored = session.get("bunker_room_instance_id")
    if stored is not None:
        if stored != instance_id:
            raise RoomError("ROOM_EXPIRED", "Сессия относится к другой комнате. Войдите заново.")
        return
    session["bunker_room_instance_id"] = instance_id
    try:
        session.save()
    except UpdateError as exc:
        raise RoomError("FORBIDDEN", "Сессия больше не существует. Войдите заново.") from exc
