"""Command registration and reusable checks for individual incoming fields."""

from collections.abc import Callable
from typing import TypeVar
from uuid import UUID

from bunker.utils.enums import CharacterAttributeType
from bunker.utils.exceptions import RoomError
from bunker.utils.types import RoomCommand

_Handler = TypeVar("_Handler", bound=Callable)


class CommandHandlers:
    """Register consumer methods by their public command names."""

    def __init__(self) -> None:
        self.handlers: dict[str, Callable] = {}

    def __call__(self, name: str) -> Callable[[_Handler], _Handler]:
        def register(handler: _Handler) -> _Handler:
            self.handlers[name] = handler
            return handler

        return register


def command_payload(command: RoomCommand, *fields: str) -> dict:
    """Read only the fields declared by the selected command handler."""
    payload = command.get("payload")
    if not isinstance(payload, dict) or set(payload) != set(fields):
        raise RoomError("INVALID_MESSAGE", "Некорректные параметры команды.")
    return dict(payload)


def command_metadata(command: RoomCommand) -> tuple[str, int]:
    """Read shared mutation metadata without inspecting command parameters."""
    if set(command) != {"type", "request_id", "expected_revision", "payload"}:
        raise RoomError("INVALID_MESSAGE", "Некорректные поля команды.")
    revision = command["expected_revision"]
    if type(revision) is not int or revision < 0:
        raise RoomError("INVALID_MESSAGE", "Некорректная версия состояния.")
    return uuid_value(command["request_id"]), revision


def uuid_value(value: str) -> str:
    """Normalize one UUID received at an input boundary."""
    if not isinstance(value, str):
        raise RoomError("INVALID_MESSAGE", "Идентификатор должен быть UUID-строкой.")
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise RoomError("INVALID_MESSAGE", "Некорректный UUID.") from exc


def attribute_type_value(value: str) -> str:
    """Read one supported character attribute type."""
    try:
        kind = CharacterAttributeType(value)
        if kind not in CharacterAttributeType.generated_types():
            raise ValueError
        return kind.value
    except (ValueError, TypeError) as exc:
        raise RoomError("INVALID_ATTRIBUTE_TYPE", "Неизвестная характеристика.") from exc


def boolean_value(value: bool) -> bool:
    """Accept JSON booleans without coercing numbers or strings."""
    if type(value) is not bool:
        raise RoomError("INVALID_MESSAGE", "Статус должен быть true или false.")
    return value


def text_value(value: str, max_length: int) -> str:
    """Read bounded text that can be serialized to Redis and JSON."""
    if not isinstance(value, str) or len(value) > max_length:
        raise RoomError("INVALID_MESSAGE", f"Значение должно быть строкой длиной до {max_length} символов.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise RoomError("INVALID_MESSAGE", "Текст содержит некорректные Unicode-символы.") from exc
    return value
