"""Django Channels consumer and registered bunker command handlers."""

import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from uuid import uuid4

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from bunker.utils.commands import (
    CommandHandlers,
    attribute_type_value,
    boolean_value,
    command_metadata,
    command_payload,
    text_value,
    uuid_value,
)
from bunker.utils.exceptions import GenerationError, RoomError
from bunker.utils.generation import generate_attribute, generate_character, generate_scenario
from bunker.utils.projections import project_room
from bunker.utils.protocol import correlation_id, decode_message, envelope, error_message, read_request_id
from bunker.utils.sessions import bind_instance, load_membership
from bunker.utils.state import RoomRepository, closed_attributes, empty_abilities
from bunker.utils.types import CommandResult, RoomCommand, RoomState
from bunker.utils.validators import ATTRIBUTE_RESULT_LIMIT

logger = logging.getLogger(__name__)
request_handlers = CommandHandlers()


class BunkerConsumer(AsyncWebsocketConsumer):
    """Keep player context and dispatch each game command to its own method."""

    def __init__(
        self,
        *args,
        repository: RoomRepository | None = None,
        character_factory: Callable[[], Awaitable[dict[str, str]]] | None = None,
        scenario_factory: Callable[[], Awaitable[dict]] | None = None,
        attribute_factory: Callable[[str], Awaitable[str]] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.repository = repository if repository is not None else RoomRepository()
        self.character_factory = character_factory or database_sync_to_async(generate_character)
        self.scenario_factory = scenario_factory or database_sync_to_async(generate_scenario)
        self.attribute_factory = attribute_factory or database_sync_to_async(generate_attribute)
        self.room_code: str | None = None
        self.player_id: str | None = None
        self.instance_id: str | None = None
        self.session_key: str | None = None
        self.entry_id: str | None = None
        self._group_name: str | None = None
        self._accepted = False
        self._last_revision = -1

    async def connect(self) -> None:
        """Bind a server-side session to one room before sending a private snapshot."""
        try:
            session = self.scope.get("session")
            self.session_key = session.session_key if session is not None else None
            code = self.scope["url_route"]["kwargs"]["room_name"]
            membership = await database_sync_to_async(load_membership)(self.session_key, code)
            self.entry_id = membership["entry_id"]
            await self.accept()
            self._accepted = True
            await self.join_room(
                code,
                membership["player_id"],
                membership["nick"],
                expected_instance_id=membership["instance_id"],
            )
            await database_sync_to_async(bind_instance)(self.session_key, self.room_code, membership, self.instance_id)
            self._group_name = f"bunker.{self.room_code}.{self.instance_id}"
            await self.channel_layer.group_add(self._group_name, self.channel_name)
            await self._send_state()
            await self._notify_changed(self._last_revision)
        except (RoomError, GenerationError) as exc:
            await self._send_error(exc)
            await self.close(code=4403 if exc.code == "FORBIDDEN" else 4404 if exc.code == "ROOM_EXPIRED" else 1013)
        except Exception as exc:
            logger.error("Bunker connect failed: %s", type(exc).__name__)
            await self._send_error(RoomError("SERVICE_UNAVAILABLE", "Не удалось подключиться к комнате."))
            await self.close(code=1013)

    async def disconnect(self, close_code: int) -> None:
        """Release this connection and the owned Redis pool on Channels teardown."""
        try:
            if self._group_name is not None:
                try:
                    await self.channel_layer.group_discard(self._group_name, self.channel_name)
                except Exception as exc:
                    logger.warning("Bunker group discard failed: %s", type(exc).__name__)
            if self.instance_id is not None:
                room = await self.leave_room()
                await self._notify_changed(room["revision"])
        except RoomError as exc:
            logger.warning("Bunker disconnect failed: %s", exc.code)
        finally:
            await self.repository.close()

    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:
        """Decode the envelope and dispatch to the command's registered method."""
        request_id = None
        session_checked = False
        try:
            command = decode_message(text_data)
            request_id = correlation_id(command)
            await self._check_session()
            session_checked = True
            result = await self.execute_command(command)
            if result is not None:
                await self._send_json(envelope("command.ok", **result))
                await self._notify_changed(result["revision"])
                await self._refresh_state()
        except (RoomError, GenerationError) as exc:
            await self._send_error(exc, request_id)
            if exc.code == "REVISION_CONFLICT":
                await self._refresh_state()
            elif exc.code in {"ROOM_EXPIRED", "NOT_CONNECTED", "MESSAGE_TOO_LARGE"}:
                await self.close(
                    code={"ROOM_EXPIRED": 4404, "NOT_CONNECTED": 4401, "MESSAGE_TOO_LARGE": 1009}[exc.code]
                )
            elif exc.code == "FORBIDDEN" and not session_checked:
                await self.close(code=4403)
        except Exception as exc:
            # Log the exception class, never payloads, private cards or DB parameters.
            logger.error("Bunker command failed: %s", type(exc).__name__)
            await self._send_error(RoomError("SERVICE_UNAVAILABLE", "Не удалось выполнить действие."), request_id)

    async def room_changed(self, event: dict) -> None:
        """Convert a group notification into this player's own snapshot."""
        if event.get("sender") == self.channel_name or event["revision"] <= self._last_revision:
            return
        await self._refresh_state()

    async def _check_session(self) -> None:
        self._require_connection()
        membership = await database_sync_to_async(load_membership)(self.session_key, self.room_code)
        if membership["entry_id"] != self.entry_id or membership["player_id"] != self.player_id:
            raise RoomError("FORBIDDEN", "Сессия входа изменилась. Подключитесь заново.")
        if membership["instance_id"] != self.instance_id:
            raise RoomError("ROOM_EXPIRED", "Сессия относится к другой комнате. Войдите заново.")

    async def _send_json(self, data: dict) -> None:
        await self.send(text_data=json.dumps(data, ensure_ascii=False))

    async def _send_error(self, error: RoomError | GenerationError, request_id: str | None = None) -> None:
        if self._accepted:
            await self._send_json(error_message(error, request_id))

    async def _send_state(self, request_id: str | None = None) -> None:
        await self._check_session()
        snapshot = await self.snapshot()
        data = envelope("room.state", **snapshot)
        if request_id is not None:
            data["request_id"] = request_id
        await self._send_json(data)
        self._last_revision = snapshot["revision"]

    async def _refresh_state(self) -> None:
        try:
            await self._send_state()
        except RoomError as exc:
            await self._send_error(exc)
            if exc.code in {"ROOM_EXPIRED", "FORBIDDEN", "NOT_CONNECTED"}:
                await self.close(code=4404 if exc.code == "ROOM_EXPIRED" else 4403)
        except Exception as exc:
            logger.error("Bunker snapshot failed: %s", type(exc).__name__)
            await self._send_error(RoomError("SERVICE_UNAVAILABLE", "Не удалось обновить комнату."))

    async def _notify_changed(self, revision: int) -> None:
        """A delivery failure does not roll back a committed operation."""
        if self._group_name is None:
            return
        try:
            await self.channel_layer.group_send(
                self._group_name, {"type": "room.changed", "revision": revision, "sender": self.channel_name}
            )
        except Exception as exc:
            logger.warning("Bunker notification failed: %s", type(exc).__name__)

    async def join_room(
        self, code: str, player_id: str, nick: str, *, expected_instance_id: str | None = None
    ) -> RoomState:
        """Bind session membership to this consumer's Channels connection."""
        if not isinstance(nick, str) or not nick.strip():
            raise RoomError("INVALID_MESSAGE", "Имя должно содержать от 1 до 32 символов.")
        nick = text_value(nick.strip(), 32)
        player_id = uuid_value(player_id)
        room = await self.repository.create_or_join(
            code,
            player_id,
            nick,
            self.channel_name,
            expected_instance_id=uuid_value(expected_instance_id) if expected_instance_id is not None else None,
            character_factory=self.character_factory,
        )
        self.room_code = room["room_id"]
        self.player_id = player_id
        self.instance_id = room["instance_id"]
        return room

    async def snapshot(self) -> dict:
        """Return public data and only this connection's private character."""
        self._require_connection()
        room = await self.repository.get(self.room_code, instance_id=self.instance_id, actor_id=self.player_id)
        return project_room(room, self.player_id)

    async def ping_room(self) -> RoomState:
        """Renew presence for the connection assigned by Channels."""
        self._require_connection()
        return await self.repository.ping(
            self.room_code, self.player_id, self.channel_name, instance_id=self.instance_id
        )

    async def leave_room(self) -> RoomState:
        """Leave only this connection, preserving the participant and character."""
        self._require_connection()
        room = await self.repository.disconnect(
            self.room_code, self.player_id, self.channel_name, instance_id=self.instance_id
        )
        self.instance_id = None
        return room

    async def execute_command(self, command: RoomCommand) -> CommandResult | None:
        """Select a handler by name; that handler checks its own parameters."""
        if not isinstance(command, dict):
            raise RoomError("INVALID_MESSAGE", "Команда должна быть JSON-объектом.")
        name = command.get("type")
        handler = request_handlers.handlers.get(name) if isinstance(name, str) else None
        if handler is None:
            raise RoomError("UNKNOWN_COMMAND", "Неизвестная команда.")
        return await handler(self, command)

    @request_handlers("room.get")
    async def get_room(self, command: dict) -> None:
        """Return the current personal snapshot without changing gameplay."""
        command_payload(command)
        previous = self._last_revision
        await self._send_state(read_request_id(command))
        if self._last_revision > previous:
            await self._notify_changed(self._last_revision)

    @request_handlers("room.ping")
    async def heartbeat(self, command: dict) -> None:
        """Renew this connection and publish any discovered presence change."""
        command_payload(command)
        request_id = read_request_id(command)
        room = await self.ping_room()
        await self._send_json(envelope("room.pong", request_id=request_id, revision=room["revision"]))
        if room["revision"] != self._last_revision:
            await self._send_state()
            await self._notify_changed(room["revision"])

    @request_handlers("round.generate")
    async def generate_round(self, command: RoomCommand) -> CommandResult:
        """Generate a complete round or leave the room unchanged on failure."""
        payload = command_payload(command)

        async def operate(room):
            self._require_host(room)
            scenario = await self.scenario_factory()
            characters = {player_id: closed_attributes(await self.character_factory()) for player_id in room["players"]}
            room["scenario"] = scenario
            room["round_id"] = str(uuid4())
            for player_id, attributes in characters.items():
                room["players"][player_id]["attributes"] = attributes
                room["players"][player_id]["abilities"] = empty_abilities()
                room["players"][player_id]["is_eliminated"] = False

        return await self._commit(command, payload, operate)

    @request_handlers("attribute.swap")
    async def swap_attribute(self, command: RoomCommand) -> CommandResult:
        """Exchange two players' values while retaining their disclosure flags."""
        payload = command_payload(command, "player_ids", "attribute_type")
        ids = payload["player_ids"]
        if not isinstance(ids, list) or len(ids) != 2:
            raise RoomError("INVALID_MESSAGE", "Выберите двух игроков для обмена.")
        payload["player_ids"] = [uuid_value(value) for value in ids]
        if payload["player_ids"][0] == payload["player_ids"][1]:
            raise RoomError("INVALID_MESSAGE", "Для обмена нужны разные игроки.")
        payload["attribute_type"] = attribute_type_value(payload["attribute_type"])

        async def operate(room):
            self._require_host(room)
            self._require_round(room)
            first, second = [
                self._player(room, player_id)["attributes"][payload["attribute_type"]]
                for player_id in payload["player_ids"]
            ]
            first["value"], second["value"] = second["value"], first["value"]

        return await self._commit(command, payload, operate)

    @request_handlers("attribute.replace")
    async def replace_attribute(self, command: RoomCommand) -> CommandResult:
        """Replace one value, generating a random value when the text is empty."""
        payload = command_payload(command, "player_id", "attribute_type", "value")
        payload["player_id"] = uuid_value(payload["player_id"])
        payload["attribute_type"] = attribute_type_value(payload["attribute_type"])
        payload["value"] = text_value(payload["value"], ATTRIBUTE_RESULT_LIMIT)

        async def operate(room):
            self._require_host(room)
            self._require_round(room)
            player = self._player(room, payload["player_id"])
            value = payload["value"]
            if not value.strip():
                value = await self.attribute_factory(payload["attribute_type"])
            player["attributes"][payload["attribute_type"]]["value"] = value

        return await self._commit(command, payload, operate)

    @request_handlers("player.set_eliminated")
    async def set_eliminated(self, command: RoomCommand) -> CommandResult:
        """Set the selected player's elimination status without removing them."""
        payload = command_payload(command, "player_id", "is_eliminated")
        payload["player_id"] = uuid_value(payload["player_id"])
        payload["is_eliminated"] = boolean_value(payload["is_eliminated"])

        async def operate(room):
            self._require_host(room)
            self._require_round(room)
            self._player(room, payload["player_id"])["is_eliminated"] = payload["is_eliminated"]

        return await self._commit(command, payload, operate)

    @request_handlers("attribute.set_revealed")
    async def set_revealed(self, command: RoomCommand) -> CommandResult:
        """Reveal or hide a field belonging to the connected player."""
        payload = command_payload(command, "attribute_type", "is_revealed")
        payload["attribute_type"] = attribute_type_value(payload["attribute_type"])
        payload["is_revealed"] = boolean_value(payload["is_revealed"])

        async def operate(room):
            self._require_round(room)
            room["players"][self.player_id]["attributes"][payload["attribute_type"]]["is_revealed"] = payload[
                "is_revealed"
            ]

        return await self._commit(command, payload, operate)

    @request_handlers("ability.update")
    async def update_ability(self, command: RoomCommand) -> CommandResult:
        """Save one of the connected player's two free-text abilities."""
        payload = command_payload(command, "index", "value", "is_revealed")
        if type(payload["index"]) is not int or payload["index"] not in (0, 1):
            raise RoomError("INVALID_MESSAGE", "Номер возможности должен быть 0 или 1.")
        payload["value"] = text_value(payload["value"], ATTRIBUTE_RESULT_LIMIT)
        payload["is_revealed"] = boolean_value(payload["is_revealed"])

        async def operate(room):
            self._require_round(room)
            room["players"][self.player_id]["abilities"][payload["index"]] = {
                "value": payload["value"],
                "is_revealed": payload["is_revealed"],
            }

        return await self._commit(command, payload, operate)

    async def _commit(
        self, command: RoomCommand, payload: dict, operation: Callable[[RoomState], Awaitable[None]]
    ) -> CommandResult:
        """Commit an already checked command with shared revision/deduplication rules."""
        self._require_connection()
        request_id, revision = command_metadata(command)
        fingerprint = hashlib.sha256(
            json.dumps(
                {"type": command["type"], "payload": payload},
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        return await self.repository.mutate(
            self.room_code,
            self.player_id,
            request_id,
            revision,
            fingerprint,
            operation,
            instance_id=self.instance_id,
            connection_id=self.channel_name,
        )

    def _require_connection(self) -> None:
        if self.instance_id is None:
            raise RoomError("NOT_CONNECTED", "Соединение не присоединено к комнате.")

    def _require_host(self, room: RoomState) -> None:
        if room["host_player_id"] != self.player_id:
            raise RoomError("FORBIDDEN", "Действие доступно только администратору.")

    @staticmethod
    def _require_round(room: RoomState) -> None:
        if room["round_id"] is None:
            raise RoomError("ROUND_NOT_STARTED", "Игра ещё не началась.")

    @staticmethod
    def _player(room: RoomState, player_id: str) -> dict:
        player = room["players"].get(player_id)
        if player is None:
            raise RoomError("PLAYER_NOT_FOUND", "Игрок не найден в этой комнате.")
        return player
