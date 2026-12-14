import json
from collections.abc import Mapping
from time import time
from typing import Any, TypedDict
from urllib.parse import quote, unquote
from uuid import uuid4

from django.conf import settings

from common.redis import CommitGuard, ExpiringValue

from .constants import BONUS_DEFINITIONS
from .redis import SudokuV2Redis, configured_redis

BoardValue = int | str


class PublicBoard(TypedDict):
    name: str
    generationId: str | None
    revision: int
    size: int
    difficulty: str | None
    values: dict[str, BoardValue]
    fixedCells: list[int]
    bonuses: dict[str, str]
    wrongCells: list[int]
    startedAt: int | None
    finishedAt: int | None
    completed: bool
    requiresGeneration: bool
    rowOrder: list[int]
    columnOrder: list[int]
    consumedBonusCells: list[int]
    activeEffects: list[dict[str, Any]]


class StoredBoard(TypedDict):
    public: PublicBoard
    solution: dict[str, int]


def empty_board(name: str, size: int = 9) -> PublicBoard:
    return {
        "name": name, "generationId": None, "revision": 0, "size": size,
        "difficulty": None, "values": {}, "fixedCells": [], "bonuses": {},
        "wrongCells": [], "startedAt": None, "finishedAt": None,
        "completed": False, "requiresGeneration": False,
        "rowOrder": list(range(size)), "columnOrder": list(range(size)),
        "consumedBonusCells": [], "activeEffects": [],
    }


class SudokuV2Storage:
    PRESENCE_EXPIRY_SECONDS = 90

    def __init__(self, redis: SudokuV2Redis | None = None) -> None:
        url = getattr(settings, 'SUDOKU_V2_REDIS_URL', '')
        self.redis = redis or (configured_redis(url) if url else SudokuV2Redis())

    @staticmethod
    def _lobby_prefix(lobby: str) -> str:
        return f"{getattr(settings, 'SUDOKU_V2_PREFIX', 'sudoku-v2')}:{quote(lobby, safe='')}"

    @classmethod
    def _contexts_key(cls, lobby: str) -> str:
        return f"{cls._lobby_prefix(lobby)}:contexts"

    @classmethod
    def _board_key(cls, lobby: str, board_name: str) -> str:
        return f"{cls._lobby_prefix(lobby)}:board:{quote(board_name, safe='')}"

    @classmethod
    def _fixed_cells_key(cls, lobby: str, board_name: str) -> str:
        return f"{cls._board_key(lobby, board_name)}:fixed-cells"

    @classmethod
    def _presence_key(cls, lobby: str, username: str) -> str:
        return f"{cls._presence_prefix(lobby)}{quote(username, safe='')}"

    @classmethod
    def _presence_prefix(cls, lobby: str) -> str:
        return f"{cls._lobby_prefix(lobby)}:presence:"

    async def acquire_presence(
        self,
        lobby: str,
        username: str,
        connection_id: str,
        *,
        request_host: bool = False,
        host_token: str = "",
    ) -> bool:
        previous_epoch = await self.get_room_epoch(lobby)
        acquired = await self.redis.acquire_room_presence(
            self._lobby_prefix(lobby),
            self._presence_key(lobby, username),
            connection_id,
            self.PRESENCE_EXPIRY_SECONDS,
            uuid4().hex,
            username=username, host_token=host_token, request_host=request_host,
        )
        if acquired:
            await self._cleanup_previous_epoch(lobby, previous_epoch)
        return acquired

    async def _cleanup_previous_epoch(self, lobby: str, previous_epoch: str | None) -> None:
        if previous_epoch and await self.get_room_epoch(lobby) != previous_epoch:
            from .twitch.registry import TwitchRegistry
            await TwitchRegistry(self).cleanup_lobby(lobby, previous_epoch)

    async def get_room_epoch(self, lobby: str) -> str | None:
        return await self.redis.get(f'{self._lobby_prefix(lobby)}:epoch')

    async def get_room_host(self, lobby: str) -> str | None:
        return await self.redis.hget(f"{self._lobby_prefix(lobby)}:host", "name")

    async def get_presence_token(self, lobby: str, name: str) -> str | None:
        return await self.redis.get(self._presence_key(lobby, name))

    async def renew_presence(
        self,
        lobby: str,
        username: str,
        connection_id: str,
    ) -> bool:
        return await self.redis.expire_if_value(
            self._presence_key(lobby, username),
            connection_id,
            self.PRESENCE_EXPIRY_SECONDS,
        )

    async def release_presence(
        self,
        lobby: str,
        username: str,
        connection_id: str,
    ) -> bool:
        previous_epoch = await self.get_room_epoch(lobby)
        released = await self.redis.release_room_presence(
            self._lobby_prefix(lobby),
            self._presence_key(lobby, username),
            connection_id,
        )
        await self._cleanup_previous_epoch(lobby, previous_epoch)
        return released

    def is_username_taken(self, lobby: str, username: str, host_token: str) -> bool:
        return self.redis.room_username_taken_sync(
            self._lobby_prefix(lobby), self._presence_key(lobby, username), username, host_token,
        )

    async def get_active_usernames(self, lobby: str) -> set[str]:
        prefix = self._presence_prefix(lobby)
        keys = await self.redis.keys(f"{prefix}*")
        return {unquote(key.removeprefix(prefix)) for key in keys}

    async def get_context(self, lobby: str, username: str) -> dict[str, Any] | None:
        raw = await self.redis.hget(self._contexts_key(lobby), username)
        context = json.loads(raw) if raw is not None else None
        return context if isinstance(context, dict) else None

    @staticmethod
    def _board_version(generation: str | None, revision: int) -> dict[str, str] | None:
        # A cleared board keeps its revision, an unassigned player has no metadata yet.
        if not generation and not revision:
            return None
        return {"generationId": str(generation), "revision": str(revision)}

    async def save_context_for_board(self, lobby: str, name: str, context: dict[str, Any],
                                     expected: tuple[str | None, int], connection_id: str) -> str:
        return await self.redis.compare_and_replace_hashes(
            self._presence_key(lobby, name), connection_id, f"{self._board_key(lobby, name)}:metadata",
            self._board_version(*expected), {}, hash_updates={self._contexts_key(lobby): {name: json.dumps(context)}},
        )

    async def get_public_board(self, lobby: str, name: str) -> PublicBoard:
        stored = await self.get_board_state(lobby, name)
        return stored["public"] if stored else empty_board(name)

    async def get_board_state(self, lobby: str, name: str) -> StoredBoard | None:
        key = self._board_key(lobby, name)
        values, fixed, metadata, solution = await self.redis.read_hashes(
            [key, self._fixed_cells_key(lobby, name), f"{key}:metadata", f"{key}:solution"]
        )
        if not values and not metadata:
            return None
        board = empty_board(name)
        if metadata.get("state"):
            state = json.loads(metadata['state'])
            board = {**empty_board(name, state.get('size', 9)), **state}
        else:
            board["requiresGeneration"] = True
        board["values"] = {index: json.loads(value) for index, value in values.items()}
        board["fixedCells"] = sorted(int(index) for index in fixed)
        supported_bonuses = {code for code, _, _ in BONUS_DEFINITIONS}
        board['bonuses'] = {index: kind for index, kind in board['bonuses'].items()
                            if kind in supported_bonuses}
        board['activeEffects'] = [effect for effect in board['activeEffects']
                                  if effect['kind'] in supported_bonuses
                                  and effect['expiresAt'] > int(time()*1000)]
        return {"public": board, "solution": {index: int(value) for index, value in solution.items()}}

    def _state_hashes(self, lobby: str, name: str, board: StoredBoard) -> dict[str, dict]:
        key, public = self._board_key(lobby, name), board['public']
        metadata = {k: v for k, v in public.items() if k not in {'values', 'fixedCells'}}
        return {
            key: {i: json.dumps(v) for i, v in public['values'].items()},
            self._fixed_cells_key(lobby, name): {str(i): '1' for i in public['fixedCells']},
            f'{key}:metadata': {'state': json.dumps(metadata), 'generationId': str(public['generationId']), 'revision': str(public['revision'])},
            f'{key}:solution': {i: str(v) for i, v in board['solution'].items()},
        }

    async def commit_boards(self, lobby: str, boards: dict[str, StoredBoard],
                            expected: Mapping[str, tuple[str | None, int, str]], *,
                            guards=(), strings: dict[str, ExpiringValue] | None = None,
                            hash_updates: dict[str, dict] | None = None) -> str:
        checks, hashes = list(guards), {}
        for name, board in boards.items():
            generation, revision, lease = expected[name]
            checks.extend([
                CommitGuard(self._presence_key(lobby, name), 'string', lease),
                CommitGuard(f'{self._board_key(lobby, name)}:metadata', 'hash', self._board_version(generation, revision)),
            ])
            hashes.update(self._state_hashes(lobby, name, board))
        return await self.redis.compare_and_write_batch(checks, hashes, strings or {}, hash_updates=hash_updates)

    async def commit_generated_boards(
        self, lobby: str, host: str | None, connection_id: str, boards: dict[str, StoredBoard],
        expected: dict[str, tuple[str | None, int, str]],
        contexts: dict[str, dict[str, Any]], previous: dict[str, dict[str, Any] | None],
    ) -> str:
        """Save boards and preferences atomically while the lobby mode is unchanged."""
        key = self._contexts_key(lobby)
        guards = [
            CommitGuard(f"{self._lobby_prefix(lobby)}:host", "hash", {"name": host} if host else None),
            CommitGuard(key, "hash", {name: json.dumps(old) if old is not None else None
                                      for name, old in previous.items()}),
        ]
        # commit_boards already checks every recipient's connection.
        if host is not None and host not in boards:
            guards.append(CommitGuard(self._presence_key(lobby, host), "string", connection_id))
        return await self.commit_boards(
            lobby, boards, expected, guards=guards,
            hash_updates={key: {name: json.dumps(context) for name, context in contexts.items()}},
        )

    async def save_board_state(
        self, lobby: str, name: str, board: StoredBoard,
        expected: tuple[str | None, int], connection_id: str,
    ) -> str:
        key = self._board_key(lobby, name)
        return await self.redis.compare_and_replace_hashes(
            self._presence_key(lobby, name), connection_id, f"{key}:metadata",
            self._board_version(*expected), self._state_hashes(lobby, name, board),
        )
