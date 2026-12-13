"""Atomic room persistence with lazy Redis connections and expiring presence."""

import json
import re
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import uuid4

from channels.db import database_sync_to_async
from django.conf import settings
from redis.asyncio import Redis
from redis.exceptions import RedisError, WatchError

from bunker.utils.exceptions import RoomError
from bunker.utils.generation import generate_abilities
from bunker.utils.types import CharacterCard, CommandResult, GeneratedCharacter, RoomState

_RoomResult = TypeVar("_RoomResult")
CharacterFactory = Callable[[], Awaitable[GeneratedCharacter]]


def room_code(value: str) -> str:
    """Normalize the code before using it in a Redis key."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9]{4,25}", value.strip()):
        raise RoomError("INVALID_MESSAGE", "Некорректный код комнаты.")
    return value.strip().upper()


def closed_attributes(values: dict[str, str]) -> dict:
    """Create independently owned, initially hidden character fields."""
    return {kind: {"value": value, "is_revealed": False} for kind, value in values.items()}


def empty_abilities() -> list[dict]:
    """Two private slots while waiting for the round to start."""
    return [{"value": "", "is_revealed": False} for _ in range(2)]


def closed_character(character: GeneratedCharacter) -> CharacterCard:
    return {
        "attributes": closed_attributes(character["attributes"]),
        "abilities": [{"value": value, "is_revealed": False} for value in character["abilities"]],
    }


class RoomRepository:
    """Store each room in one CAS-protected document, never clearing a Redis DB."""

    def __init__(
        self,
        *,
        client: Redis | None = None,
        clock: Callable[[], float] = time.time,
        ttl: int = 7200,
        lease_seconds: int = 75,
        retries: int = 3,
        abilities_factory: Callable[[], Awaitable[list[str]]] | None = None,
    ) -> None:
        if min(ttl, lease_seconds, retries) <= 0:
            raise ValueError("TTL, connection lease and retries must be positive")
        self._client = client
        self._owns_client = client is None
        self.clock = clock
        self.ttl = ttl
        self.lease_seconds = lease_seconds
        self.retries = retries
        self.abilities_factory = abilities_factory or database_sync_to_async(generate_abilities)

    @property
    def client(self) -> Redis:
        """Create the pool only when a room operation needs Redis."""
        if self._client is None:
            self._client = Redis.from_url(
                getattr(settings, "BUNKER_REDIS_URL", "redis://127.0.0.1:6379/2"),
                decode_responses=True,
                socket_connect_timeout=3,
                socket_timeout=3,
            )
        return self._client

    async def close(self) -> None:
        """Release only the pool owned by this repository."""
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def key(code: str) -> str:
        return f"bunker:v2:room:{room_code(code)}"

    @staticmethod
    def _new_room(code: str) -> RoomState:
        return {
            "schema_version": 2,
            "room_id": code,
            "instance_id": str(uuid4()),
            "revision": 0,
            "round_id": None,
            "host_player_id": None,
            "scenario": None,
            "players": {},
            "processed_commands": [],
        }

    @staticmethod
    def _prune_connections(room: RoomState, now: float) -> None:
        changed = False
        for player in room["players"].values():
            was_online = bool(player["connections"])
            player["connections"] = {key: expiry for key, expiry in player["connections"].items() if expiry > now}
            changed |= was_online != bool(player["connections"])
        if changed:
            room["revision"] += 1

    async def _edit(
        self,
        code: str,
        action: Callable[[RoomState, float], Awaitable[_RoomResult]],
        *,
        instance_id: str | None = None,
        allow_create: bool = False,
        persist_unchanged: bool = True,
    ) -> _RoomResult:
        code = room_code(code)
        key = self.key(code)
        for _ in range(self.retries):
            try:
                async with self.client.pipeline() as pipe:
                    await pipe.watch(key)
                    raw = await pipe.get(key)
                    if raw is None:
                        if not allow_create or instance_id is not None:
                            raise RoomError(
                                "ROOM_EXPIRED",
                                "Комната больше не существует. Войдите заново.",
                            )
                        room = self._new_room(code)
                    else:
                        room = json.loads(raw)
                        if room.get("schema_version") not in (1, 2):
                            raise RoomError(
                                "SERVICE_UNAVAILABLE",
                                "Версия состояния комнаты не поддерживается.",
                            )
                    if instance_id is not None and room["instance_id"] != instance_id:
                        raise RoomError(
                            "ROOM_EXPIRED",
                            "Под этим кодом создана другая комната. Войдите заново.",
                        )
                    if room["schema_version"] == 1:
                        for player in room["players"].values():
                            player["abilities"] = [
                                {"value": value, "is_revealed": False}
                                for value in await self.abilities_factory()
                            ] if room["round_id"] else empty_abilities()
                        room["schema_version"] = 2
                        room["revision"] += 1
                    now = self.clock()
                    self._prune_connections(room, now)
                    result = await action(room, now)
                    encoded = json.dumps(room, ensure_ascii=False, allow_nan=False)
                    if not persist_unchanged and encoded == raw:
                        return result
                    pipe.multi()
                    pipe.set(key, encoded, ex=self.ttl)
                    await pipe.execute()
                    return result
            except WatchError:
                continue
            except RedisError as exc:
                raise RoomError("SERVICE_UNAVAILABLE", "Хранилище комнат временно недоступно.") from exc
        raise RoomError(
            "CONFLICT",
            "Комната изменилась одновременно. Обновите данные и повторите действие.",
        )

    @staticmethod
    def _member(room: RoomState, actor_id: str, connection_id: str | None = None) -> dict:
        player = room["players"].get(actor_id)
        if player is None:
            raise RoomError("FORBIDDEN", "Вы не участник этой комнаты.")
        if connection_id is not None and connection_id not in player["connections"]:
            raise RoomError("NOT_CONNECTED", "Соединение устарело. Подключитесь повторно.")
        return player

    async def get(self, code: str, *, instance_id: str | None = None, actor_id: str | None = None) -> RoomState:
        """Read without writing unless stale presence needs to be persisted."""

        async def read(room, now):
            if actor_id is not None:
                self._member(room, actor_id)
            return room

        return await self._edit(code, read, instance_id=instance_id, persist_unchanged=False)

    async def create_or_join(
        self,
        code: str,
        player_id: str,
        nick: str,
        connection_id: str,
        *,
        character_factory: CharacterFactory,
        expected_instance_id: str | None = None,
    ) -> RoomState:
        """Atomically assign the first host and restore or add one participant."""

        async def join(room, now):
            if any(
                player["id"] != player_id and player["nick"].casefold() == nick.casefold()
                for player in room["players"].values()
            ):
                raise RoomError("NICK_TAKEN", "Это имя уже занято в комнате.")
            player = room["players"].get(player_id)
            if player is None:
                card = closed_character(await character_factory()) if room["round_id"] else {
                    "attributes": {}, "abilities": empty_abilities(),
                }
                player = {
                    "id": player_id,
                    "nick": nick,
                    "joined_at": now,
                    "is_eliminated": False,
                    **card,
                    "connections": {},
                }
                room["players"][player_id] = player
                if room["host_player_id"] is None:
                    room["host_player_id"] = player_id
            was_online = bool(player["connections"])
            renamed = player["nick"] != nick
            player["nick"] = nick
            player["connections"][connection_id] = now + self.lease_seconds
            if not was_online or renamed:
                room["revision"] += 1
            return room

        return await self._edit(code, join, instance_id=expected_instance_id, allow_create=True)

    async def ping(self, code: str, actor_id: str, connection_id: str, *, instance_id: str) -> RoomState:
        """Renew one live connection without changing the gameplay revision."""

        async def renew(room, now):
            player = self._member(room, actor_id, connection_id)
            player["connections"][connection_id] = now + self.lease_seconds
            return room

        return await self._edit(code, renew, instance_id=instance_id)

    async def disconnect(self, code: str, actor_id: str, connection_id: str, *, instance_id: str) -> RoomState:
        """Remove just this connection; retain the player, host and character."""

        async def leave(room, now):
            player = self._member(room, actor_id)
            was_online = bool(player["connections"])
            player["connections"].pop(connection_id, None)
            if was_online and not player["connections"]:
                room["revision"] += 1
            return room

        return await self._edit(code, leave, instance_id=instance_id)

    async def mutate(
        self,
        code: str,
        actor_id: str,
        request_id: str,
        expected_revision: int,
        fingerprint: str,
        operation: Callable[[RoomState], Awaitable[None]],
        *,
        instance_id: str,
        connection_id: str,
    ) -> CommandResult:
        """Apply one command or return its remembered result, as one Redis write."""

        async def apply(room, now):
            player = self._member(room, actor_id, connection_id)
            for previous in room["processed_commands"]:
                if previous["actor_id"] == actor_id and previous["request_id"] == request_id:
                    if previous["fingerprint"] != fingerprint:
                        raise RoomError(
                            "REQUEST_ID_REUSED",
                            "Идентификатор запроса уже использован для другого действия.",
                        )
                    return {
                        "request_id": request_id,
                        "revision": previous["revision"],
                        "duplicate": True,
                    }
            if room["revision"] != expected_revision:
                raise RoomError(
                    "REVISION_CONFLICT",
                    "Состояние изменилось. Получите свежий снимок комнаты.",
                )
            await operation(room)
            player["connections"][connection_id] = now + self.lease_seconds
            room["revision"] += 1
            room["processed_commands"].append(
                {
                    "actor_id": actor_id,
                    "request_id": request_id,
                    "fingerprint": fingerprint,
                    "revision": room["revision"],
                }
            )
            room["processed_commands"] = room["processed_commands"][-100:]
            return {
                "request_id": request_id,
                "revision": room["revision"],
                "duplicate": False,
            }

        return await self._edit(code, apply, instance_id=instance_id)
