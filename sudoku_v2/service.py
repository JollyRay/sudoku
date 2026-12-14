from collections.abc import Iterable
from copy import deepcopy
from random import choice, sample
from time import time
from typing import Any, cast
from uuid import uuid4

from django.templatetags.static import static

from game.models import Difficulty, SudokuBoard, SudokuCell

from .bonus_rules import BonusRequest
from .bonus_service import BonusService
from .constants import (
    BOARD_SIDE,
    BONUS_DEFINITIONS,
    SUPPORTED_SIZES,
    SYMBOL_PRESET_DEFINITIONS,
    allowed_values,
)
from .storage import BoardValue, PublicBoard, StoredBoard, SudokuV2Storage, empty_board
from .twitch.registry import TwitchRegistry
from .user_context import normalize_context, valid_board_value, valid_cell_index


class SudokuV2Error(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class SudokuV2Service:
    def __init__(self, lobby: str, username: str, storage: SudokuV2Storage,
                 connection_id: str) -> None:
        self.lobby = lobby
        self.username = username
        self.storage = storage
        self.connection_id = connection_id

    @staticmethod
    def now_ms() -> int:
        return int(time() * 1000)

    async def get_twitch_status(self, data):
        registry=TwitchRegistry(self.storage)
        epoch=await self.storage.get_room_epoch(self.lobby)
        active=bool(await self.storage.redis.get(registry.prefix+':active-worker'))
        bindings=[]
        for binding in await registry.list_active():
            if binding['lobby']!=self.lobby or binding['roomEpoch']!=epoch: continue
            status=await registry.get_status(binding)
            bindings.append({key:binding[key] for key in ('channel','owner','bindingId','cooldownSeconds')}
                | {'status':status['status'] if status else ('connecting' if active else 'disabled'),
                   'reason':status['reason'] if status else ('join' if active else 'worker_unavailable')})
        states={binding['status'] for binding in bindings}
        worker_status=next((state for state in ('auth_error','error','connecting','connected') if state in states),'disabled')
        return {'requestId':data.get('requestId'),'bindings':bindings,'workerStatus':worker_status,'serverNow':self.now_ms()}

    async def _check_twitch_access(self) -> None:
        host = await self.storage.get_room_host(self.lobby)
        if host is not None and host != self.username:
            raise SudokuV2Error("host_only", "В этой комнате каналами Twitch управляет только хост.")

    async def connect_twitch(self, data):
        await self._check_twitch_access()
        await TwitchRegistry(self.storage).register(
            self.lobby, self.username, self.connection_id, data.get('channel'), data.get('cooldownSeconds', 0),
        )
        return await self.get_twitch_status(data)

    async def disconnect_twitch(self, data):
        await self._check_twitch_access()
        await TwitchRegistry(self.storage).disconnect(self.lobby, self.username, self.connection_id, data.get('channel'))
        return await self.get_twitch_status(data)

    @staticmethod
    async def get_catalog() -> dict[str, Any]:
        labels = {"easy": "Лёгкая", "medium": "Средняя", "hard": "Сложная"}
        difficulties = [
            {"value": name, "label": labels.get(name, name)}
            async for name in Difficulty.objects.order_by("top_limit").values_list("name", flat=True)
        ]
        return {
            "difficulties": difficulties, "sizes": list(SUPPORTED_SIZES),
            "bonuses": [{"id": code, "label": label, "symbol": symbol}
                        for code, label, symbol in BONUS_DEFINITIONS],
            "symbolPresets": [{"id": code, "label": label, "imageUrl": static(path) if path else None}
                              for code, label, path in SYMBOL_PRESET_DEFINITIONS],
        }

    async def get_board_data(self, data: dict[str, Any]) -> dict[str, Any]:
        catalog = await self.get_catalog()
        context = await self.storage.get_context(self.lobby, self.username)
        boards = await self.get_participant_boards()
        own_board = next(b for b in boards if b['name'] == self.username)
        context = self._restore_context(context, own_board, catalog)
        return {"board": own_board, "hostName": await self.storage.get_room_host(self.lobby),
                "boards": boards, "config": context, "catalog": catalog, "serverNow": self.now_ms()}

    @staticmethod
    def _restore_context(
        context: dict[str, Any] | None, board: PublicBoard, catalog: dict[str, Any], *, reset_values: bool = False,
    ) -> dict[str, Any]:
        # Legacy contexts could contain arbitrary fields. Never echo private data.
        fields = {'username', 'preferences'}
        if not reset_values:
            fields.add('allowedValues')
        safe_context = {key: value for key, value in (context or {}).items() if key in fields}

        try:
            return normalize_context(safe_context, board["name"], catalog, board_size=board["size"])
        except ValueError:
            return normalize_context({}, board["name"], catalog, board_size=board["size"])

    async def get_participant_boards(self) -> list[PublicBoard]:
        names = await self.storage.get_active_usernames(self.lobby)
        names.add(self.username)
        return [await self.storage.get_public_board(self.lobby, name) for name in sorted(names)]

    async def set_context(self, data: dict[str, Any]) -> dict[str, Any]:
        catalog = await self.get_catalog()
        host = await self.storage.get_room_host(self.lobby)
        settings = {key: value for key, value in data.items() if key != "generationId"}
        for _ in range(8):
            board = await self.storage.get_public_board(self.lobby, self.username)
            if data.get('generationId') != board['generationId']:
                raise SudokuV2Error('stale_context', 'Доска изменилась. Обновляем настройки.')
            try:
                context = normalize_context(settings, self.username, catalog, board_size=board['size'])
            except ValueError as error:
                raise SudokuV2Error("invalid_context", "Не удалось сохранить настройки.") from error
            if host:
                # Only the assignment changes these fields in a hosted room.
                fixed = self._puzzle_preferences(board, catalog)
                supplied = data.get("preferences", {})
                if any(key in supplied and supplied[key] != value for key, value in fixed.items()):
                    raise SudokuV2Error("host_only", "Параметры доски задаются в меню хоста.")
                context["preferences"].update(fixed)
            expected = (board['generationId'], board['revision'])
            result = await self.storage.save_context_for_board(self.lobby, self.username, context, expected, self.connection_id)
            if result == 'replaced':
                raise SudokuV2Error("connection_replaced")
            if result == 'saved':
                return {"config": context}
        raise SudokuV2Error('board_busy', 'Доска обновляется. Попробуйте ещё раз.')

    async def set_value(self, data: dict[str, Any]) -> dict[str, Any]:
        if data.get("boardName") != self.username:
            raise SudokuV2Error("board_access_denied", "Нельзя изменять чужую доску.")
        index, value = data.get("cellIndex"), data.get("value")
        bonus_service, event_id = BonusService(self.storage), uuid4().hex
        for _ in range(8):
            board = await self.storage.get_board_state(self.lobby, self.username)
            if board is None or not board["public"]["generationId"] or board["public"]["requiresGeneration"]:
                raise SudokuV2Error("board_requires_generation", "Создайте новую доску, чтобы начать игру.")
            size = board['public']['size']
            if not valid_cell_index(index, size) or not await self.valid_value(value, size):
                raise SudokuV2Error("invalid_value", "Недопустимая клетка или значение.")
            if data.get("generationId") != board["public"]["generationId"]:
                raise SudokuV2Error("stale_generation", "Доска уже обновилась. Выберите клетку ещё раз.")
            now = self.now_ms()
            updated = self.apply_value(board, cast(int, index), cast(BoardValue, value), now)
            public, event = board['public'], None
            kind = public['bonuses'].get(str(index))
            if kind and value == board['solution'].get(str(index)) and index not in public['consumedBonusCells']:
                updated['public']['consumedBonusCells'] = sorted([*public['consumedBonusCells'], index])
                targets, expected = await bonus_service.collect_targets(self.lobby, ['*'], exclude_name=self.username)
                if targets:
                    targets, event = bonus_service.prepare(targets, BonusRequest(kind, ['*'], {}),
                        event_id, now, {'type': 'cell', 'name': self.username})
                    # The consumed marker on the source is part of the same public delta.
                    event['targets'].append(updated['public'])
                targets[self.username] = updated
                expected[self.username] = (public['generationId'], public['revision'], self.connection_id)
                result = await self.storage.commit_boards(self.lobby, targets, expected)
                if result != 'saved' and await self.storage.get_presence_token(self.lobby, self.username) != self.connection_id:
                    result = 'replaced'
            else:
                result = await self.storage.save_board_state(
                    self.lobby, self.username, updated,
                    (public['generationId'], public['revision']), self.connection_id,
                )
            if result == "replaced":
                raise SudokuV2Error("connection_replaced")
            if result == "saved":
                response = {"boardName": self.username, "cellIndex": index, "value": value,
                            "board": updated["public"], "serverNow": self.now_ms()}
                if event:
                    response['_bonus_event'] = event
                return response
        raise SudokuV2Error("board_busy", "Доска обновляется. Попробуйте ещё раз.")

    @staticmethod
    def apply_value(board: StoredBoard, cell_index: int, value: BoardValue, now_ms: int) -> StoredBoard:
        public = board["public"]
        if public["completed"]:
            raise SudokuV2Error("board_completed", "Доска решена. Можно начать новую игру.")
        if cell_index in public["fixedCells"]:
            raise SudokuV2Error("immutable_cell", "Исходные клетки нельзя менять.")
        if (value != "" and public["values"].get(str(cell_index)) != value
                and sum(v == value for v in public["values"].values()) >= public["size"]):
            raise SudokuV2Error("digit_limit_reached", "Все экземпляры этой цифры уже на доске.")
        updated = deepcopy(board)
        public = updated["public"]
        public["values"][str(cell_index)] = value
        public["wrongCells"] = sorted(int(i) for i, v in public["values"].items()
                                      if v != "" and v != board["solution"].get(i))
        public["completed"] = len(board["solution"]) == public['size'] ** 2 and all(
            public["values"].get(i) == v for i, v in board["solution"].items()
        )
        public["finishedAt"] = now_ms if public["completed"] else None
        public["revision"] += 1
        return updated

    @staticmethod
    def _puzzle_preferences(board: PublicBoard, catalog: dict[str, Any]) -> dict[str, Any]:
        difficulty = board["difficulty"]
        if difficulty is None:
            difficulty = normalize_context({}, board["name"], catalog)["preferences"]["difficulty"]
        return {"size": board["size"], "difficulty": difficulty}

    async def _new_board(self, name: str, difficulty: str, size: int) -> StoredBoard:
        if not isinstance(difficulty, str) or not difficulty or type(size) is not int or size not in SUPPORTED_SIZES:
            raise SudokuV2Error("invalid_board", "Этот размер или сложность недоступны.")
        board = await self.get_random_board(difficulty, size)
        if board is None:
            raise SudokuV2Error("board_not_found", "Для этой сложности пока нет задач. Выберите другую.")
        public = board["public"]
        mutable = [index for index, value in public["values"].items() if value == ""]
        public.update(name=name, generationId=uuid4().hex, difficulty=difficulty, completed=not mutable)
        public["bonuses"] = {i: choice(BONUS_DEFINITIONS)[0] for i in sample(mutable, min(6, len(mutable)))}
        return board

    def _start_boards(self, boards: Iterable[StoredBoard]) -> None:
        now = self.now_ms()
        for board in boards:
            public = board["public"]
            if public["generationId"]:
                public["startedAt"] = now
                public["finishedAt"] = now if public["completed"] else None

    async def generate_board(self, data: dict[str, Any]) -> dict[str, Any]:
        if await self.storage.get_room_host(self.lobby):
            raise SudokuV2Error("host_only", "Доски создаёт хост в своём меню.")
        board = await self._new_board(
            self.username, data.get("difficulty", "medium"), data.get("size", BOARD_SIDE),
        )
        contexts = await self._save_generated_boards({self.username: board})
        return {"board": board["public"], "config": contexts[self.username], "serverNow": self.now_ms()}

    async def generate_boards(self, data: dict[str, Any]) -> dict[str, Any]:
        if await self.storage.get_room_host(self.lobby) != self.username:
            raise SudokuV2Error("host_only", "Только хост может создавать доски.")
        assignments = data.get("assignments")
        if not isinstance(assignments, list) or not assignments:
            raise SudokuV2Error("invalid_board", "Выберите игроков и параметры досок.")

        boards: dict[str, StoredBoard] = {}
        players = {}
        for item in assignments:
            name = item.get("boardName") if isinstance(item, dict) else None
            if not isinstance(name, str) or not 1 <= len(name) <= 32 or name in boards:
                raise SudokuV2Error("invalid_board", "Проверьте список игроков.")
            lease = self.connection_id if name == self.username else await self.storage.get_presence_token(self.lobby, name)
            if not lease:
                raise SudokuV2Error("target_left", "Игрок вышел из комнаты. Обновите выбор.")
            players[name] = (lease, item.get("confirmReset"))
            remove = item.get("remove", False)
            if type(remove) is not bool:
                raise SudokuV2Error("invalid_board", "Проверьте параметры доски.")
            if remove:
                boards[name] = {"public": empty_board(name), "solution": {}}
            else:
                boards[name] = await self._new_board(name, item.get("difficulty"), item.get("size"))

        await self._save_generated_boards(boards, host_assignments=players)
        return {"updates": [board["public"] for board in boards.values()], "serverNow": self.now_ms()}

    async def _save_generated_boards(
        self, boards: dict[str, StoredBoard], *,
        host_assignments: dict[str, tuple[str, str | None]] | None = None,
    ) -> dict[str, dict[str, Any]]:
        host = self.username if host_assignments is not None else None
        catalog = await self.get_catalog()
        for attempt in range(8):
            expected, previous, contexts = {}, {}, {}
            for name, board in boards.items():
                old = await self.storage.get_public_board(self.lobby, name)
                public = board["public"]
                lease = self.connection_id
                if host_assignments is not None:
                    lease, confirmation = host_assignments[name]
                    if attempt and await self.storage.get_presence_token(self.lobby, name) != lease:
                        raise SudokuV2Error("target_left", "Состав комнаты изменился. Обновите выбор.")
                    needs_confirmation = public["generationId"] is None or not old["completed"]
                    if needs_confirmation and old["generationId"] and confirmation != old["generationId"]:
                        raise SudokuV2Error("reset_required", "Подтвердите замену или удаление досок.")

                expected[name] = (old["generationId"], old["revision"], lease)
                public["revision"] = old["revision"] + 1
                previous[name] = await self.storage.get_context(self.lobby, name)
                contexts[name] = self._restore_context(previous[name], public, catalog, reset_values=True)
                contexts[name]["preferences"].update(self._puzzle_preferences(public, catalog))

            self._start_boards(boards.values())
            result = await self.storage.commit_generated_boards(
                self.lobby, host, self.connection_id, boards, expected, contexts, previous,
            )
            if result == "saved":
                return contexts
            if await self.storage.get_presence_token(self.lobby, self.username) != self.connection_id:
                raise SudokuV2Error("connection_replaced")
        raise SudokuV2Error("board_busy", "Доски обновляются. Попробуйте ещё раз.")

    async def valid_value(self, value: Any, size: int = 9) -> bool:
        if not valid_board_value(value, size):
            return False
        if value == "":
            return True
        context = await self.storage.get_context(self.lobby, self.username)
        return value in (context or {}).get("allowedValues", allowed_values(size))

    @staticmethod
    async def get_random_board(difficulty: str, size: int) -> StoredBoard | None:
        board = await SudokuBoard.objects.for_size(size).filter(difficulty__name=difficulty).order_by("?").afirst()
        if board is None:
            return None
        cells = [cell async for cell in SudokuCell.objects.filter(board=board)
                 .order_by("number").values("number", "value", "is_empty")]
        if ({cell["number"] for cell in cells} != set(range(size * size))
                or any(type(c["value"]) is not int or not 1 <= c["value"] <= size for c in cells)):
            return None
        public = empty_board("", size)
        public["values"] = {str(c["number"]): "" if c["is_empty"] else c["value"] for c in cells}
        public["fixedCells"] = [c["number"] for c in cells if not c["is_empty"]]
        return {"public": public, "solution": {str(c["number"]): c["value"] for c in cells}}
