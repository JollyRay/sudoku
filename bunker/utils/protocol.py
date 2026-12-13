"""WebSocket v1 envelopes; command-specific validation lives in its handler."""

import json

from bunker.utils.commands import uuid_value
from bunker.utils.exceptions import GenerationError, RoomError

VERSION = 1
MAX_MESSAGE_BYTES = 16 * 1024


def _unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError("Non-JSON number")


def decode_message(text: str | None) -> dict:
    """Decode a bounded JSON object and remove its transport version."""
    if not isinstance(text, str):
        raise RoomError("INVALID_MESSAGE", "Поддерживаются только текстовые JSON-сообщения.")
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise RoomError("INVALID_MESSAGE", "Некорректный Unicode в сообщении.") from exc
    if size > MAX_MESSAGE_BYTES:
        raise RoomError("MESSAGE_TOO_LARGE", "Сообщение превышает 16 КиБ.")
    try:
        message = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    except (ValueError, RecursionError) as exc:
        raise RoomError("INVALID_JSON", "Некорректный JSON.") from exc
    if not isinstance(message, dict):
        raise RoomError("INVALID_MESSAGE", "Сообщение должно быть JSON-объектом.")
    if type(message.get("version")) is not int or message["version"] != VERSION:
        raise RoomError("UNSUPPORTED_VERSION", "Поддерживается версия протокола 1.")
    message.pop("version")
    return message


def read_request_id(command: dict) -> str:
    """Validate shared metadata of room.get and room.ping."""
    if set(command) != {"type", "request_id", "payload"}:
        raise RoomError("INVALID_MESSAGE", "Некорректные поля команды чтения.")
    return uuid_value(command["request_id"])


def correlation_id(command: dict) -> str | None:
    """Echo only a valid UUID in an error, never arbitrary client text."""
    try:
        return uuid_value(command.get("request_id"))
    except RoomError:
        return None


def envelope(kind: str, **data) -> dict:
    return {"version": VERSION, "type": kind, **data}


def error_message(error: RoomError | GenerationError, request_id: str | None = None) -> dict:
    return envelope(
        "command.error",
        request_id=request_id,
        error={"code": error.code, "message": str(error), "fields": {}},
    )
