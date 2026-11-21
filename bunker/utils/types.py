"""JSON structures stored for a bunker room and returned by its commands."""

from typing import Any, TypedDict


class CharacterAttribute(TypedDict):
    value: str
    is_revealed: bool


class RoomPlayer(TypedDict):
    id: str
    nick: str
    joined_at: float
    is_eliminated: bool
    attributes: dict[str, CharacterAttribute]
    abilities: list[CharacterAttribute]
    connections: dict[str, float]


class CommandResult(TypedDict):
    request_id: str
    revision: int
    duplicate: bool


class RoomState(TypedDict):
    schema_version: int
    room_id: str
    instance_id: str
    revision: int
    round_id: str | None
    host_player_id: str | None
    scenario: dict[str, Any] | None
    players: dict[str, RoomPlayer]
    processed_commands: list[dict[str, Any]]


class RoomCommand(TypedDict):
    type: str
    request_id: str
    expected_revision: int
    payload: dict[str, Any]
