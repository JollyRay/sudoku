# Bunker Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Переработать только приложение `bunker`: взвешенная генерация атрибутов и сценария, две страницы и согласованный WebSocket, демоданные с загрузкой одной командой.

**Architecture:** Справочники `Parameter` и `Scenario` находятся в Django ORM. Генератор и валидаторы отделены от транспорта; состояние каждой комнаты хранится одним атомарно обновляемым документом Redis. Channels доставляет уведомления об изменениях, а каждому участнику сервер строит персональный снимок; интерфейс — Django templates и обычный JavaScript.

**Tech Stack:** Имеющиеся Python 3.11 / Django 5.0.0 / Channels 4.1.0 / channels-redis 4.2.0, SQLite, Redis, HTML/CSS/JS. Версии взяты из ветки `bunker`, обновление не является частью задачи.

**Spec:** [Требования и решения](../specs/2026-11-14-bunker-rebuild.md).

План основан на `refs/heads/bunker` = `2cb09ab`. При анализе была активна `voice`; после утверждения плана выполнено переключение на `bunker`. Task 1 принят и закоммичен (`c3d38be`), Task 2–3 приняты и закоммичены (`dd179ce`). Task 4 реализован и ожидает валидации; Task 5–6 не начаты. Каждый следующий Task начинается только после пользовательской валидации предыдущего. Указанные в шаблонном заголовке superpowers-навыки в установленном наборе отсутствуют.

## Global Constraints

- «Только bunker; остальные приложения сохранить» — прямое уточнение пользователя.
- «id тоже должен быть, идейная 4-ая колонка - это вес»; случайный выбор учитывает вес.
- Две пользовательские HTML-страницы: вход и лобби; сценарий, личная таблица, общая таблица.
- Админское меню первого игрока: генерация, обмен, замена/случайная замена, выбыл/вернуть.
- Игровые команды — WebSocket; закрытые чужие значения не отправляются клиенту.
- Новую разработку вести в существующей ветке `bunker`, после проверки чистоты дерева; изменения `voice` не переносить автоматически.
- Не стирать `db.sqlite3`, чужие Redis-ключи, приложения `game`/`voice` и локальные миграции.

## Review Focus

1. Пустой справочник, нулевые веса, неверные JSON/плейсхолдеры: явная ошибка, комната остаётся прежней — задачи 2–3.
2. Два первых входа одновременно, повторное подключение и две вкладки: один host, один player на сессию — задачи 3–4.
3. Чужое закрытое поле после обмена/замены/reconnect: значение отсутствует в сетевом payload — задачи 3–5.
4. Повтор команды и гонки: обмен/генерация не выполняются дважды; нет частично записанной комнаты — задачи 3–4.
5. Существующая БД с локальными миграциями и повторная загрузка seed: нет конфликта схемы, дублей и удаления пользовательских данных — задачи 2 и 6.

## Что уже есть и что меняется

| Область | Состояние прототипа | Действие |
|---|---|---|
| Каркас | AppConfig, URLs, ASGI, admin, два шаблона, static | Сохранить точки подключения и файлы, заменить прикладное содержимое |
| Модели | Parameter: title, column_type, tags, weight, extra_param; Tag | Адаптировать Parameter, удалить Tag/связь через миграции; добавить Scenario |
| Генерация | Выбор с весами, неявные min/max/choices, json.loads(JSONField), повтор всех ошибок | Новый строгий формат gap_type, отдельные методы, проверяемые ошибки |
| Consumer | Семь kind-команд, логика Redis и игры перемешана | Методы команд AsyncWebsocketConsumer с отдельными проверками; Redis/проекции в utils |
| Сценарий | `story: {}` | Справочник, генерация, хранение, отображение |
| Игрок | Cookie nick, списки Redis, дубли вкладок | Серверная сессия, стабильный UUID, отдельная видимость соединений |
| UI | Админ-панель, раскрытие, карточки/таблица, кража | Сценарий + две таблицы, четыре админских операции, русский UI, reconnect |
| Данные | Нет seed; миграции скрыты .gitignore | Отслеживаемые миграции, валидируемый seed и команда |

Подробные свидетельства: [findings.md](../../../.planning/2026-11-14-bunker-rebuild/findings.md).

## Целевая структура файлов

| Файлы | Ответственность |
|---|---|
| `bunker/models.py`, `bunker/utils/enums.py`, `bunker/admin.py` | Справочники, типы, редактирование и валидация в admin |
| `bunker/utils/{validators,generation,exceptions}.py` | Формат аргументов, взвешенный выбор, форматирование и ошибки |
| `bunker/utils/{types,state}.py` | Типы состояния, Redis CAS/TTL, revision и дедупликация |
| `bunker/consumers.py`, `bunker/utils/{commands,projections}.py` | Реестр/методы игровых команд и видимость данных конкретного игрока |
| `bunker/utils/protocol.py`, `bunker/consumers.py`, `bunker/routing.py` | Проверка входящих сообщений, диспетчеризация и доставка |
| `bunker/forms.py`, `bunker/views.py`, `bunker/urls.py` | Независимый от game вход и серверная сессия |
| `bunker/templates/bunker/{hub,lobby}.html` | Две страницы на существующем base.html |
| `bunker/static/bunker/js/{socket,room}.js`, `bunker/static/bunker/css/bunker-style.css` | Подключение/контракт и отображение снимка |
| `bunker/migrations/0001…0005…` | Реальная существующая цепочка и новая схема/конвертация |
| `bunker/data/demo.json`, `bunker/management/commands/seed_bunker.py` | Демонстрационный набор и загрузчик |
| `bunker/tests/test_*.py`, `bunker/tests/settings.py`, `bunker/tests/urls.py` | Изолированные проверки без запуска чужих destructive ready() |
| `docs/bunker/{README,websocket}.md` | Запуск, данные, финальный контракт |
| `.gitignore`, `common/redis.py`, `sudoku/asgi.py`, `sudoku/settings.py`, `Makefile` | Только необходимые изменения миграций, подключения и конфигурации |

Удаляемые после замены: `bunker/stub.py`, `bunker/static/bunker/js/bunkerWebsocket.js`; старые классы `ClientEventService` и прежний `BunkerConsumer`, лишние обработчики и CSS. `__init__.py`, `apps.py`, каталог migrations сохраняются. Общий `base.html` остаётся в game.

## Модели и генератор

### Parameter: пять полей, включая id

| Поле | Тип и правила |
|---|---|
| `id` | BigAutoField |
| `attribute_type` | CharField(32), CharacterAttributeType(TextChoices), индекс |
| `name` | TextField; непустой текст-шаблон, максимум 2000 символов на уровне валидации |
| `arguments` | JSONField(default=dict, blank=True), только объект |
| `weight` | PositiveIntegerField(default=1), 0 исключает из генерации |

Уникальность `(attribute_type, name)` предотвращает точные дубли в одном типе и даёт естественный ключ seed. Одинаковое название разных типов допустимо. Итоговая строка ограничена 4000 символами. Набор enum — десять существующих категорий; однобуквенные значения преобразовать data migration.

`Scenario`: `id`, `name` (CharField(200), unique), `template` (TextField, максимум 10000), `arguments` (JSONField, default=dict), `weight` (>=0, default=1). Готовый текст максимум 20000 символов. Общий форматтер и валидатор, отдельный выбор сценария.

Пример атрибута:

```json
{
  "attribute_type": "profession",
  "name": "{job}, стаж {years} лет",
  "arguments": {
    "job": {"gap_type": "select", "args": ["Врач", "Инженер", "Агроном"]},
    "years": {"gap_type": "range", "min": 1, "max": 35}
  },
  "weight": 5
}
```

Поддержать только `range` и `select` на старте. Реестр обработчиков фиксирован кодом; `eval`, произвольных импортов и выражений нет. Разрешены простые имена `{field_name}`, повтор одного имени использует одно выбранное значение; `{{`/`}}` — литералы. Запретить доступ через точку/индексы, позиционные поля, format-spec и conversion; набор полей и ключей arguments должен совпадать. Проверить неизвестный gap_type, пустой args, неверные типы, min > max. Строка без пропусков принимает `{}`.

Интерфейсы:

```text
validate_template(template: str, arguments: dict) -> None  # ValidationError
render_template(template: str, arguments: dict, *, rng: Random | None = None) -> str
generate_attribute(attribute_type: CharacterAttributeType, *, rng: Random | None = None) -> str
generate_character(*, rng: Random | None = None) -> dict[str, str]
generate_scenario(*, rng: Random | None = None) -> GeneratedScenario
GeneratedScenario = {template_id: int, name: str, text: str}
```

Выбор из всех подходящих записей с положительными весами — пропорционально weight. Генератор персонажа загружает кандидатов одним запросом и группирует через itertools.groupby с сортировкой по типу. Возвращает ровно десять готовых строк либо `NO_CANDIDATES`. По замечанию пользователя валидация выполняется на входе в БД: Model.clean/save, admin и будущий seed используют общий validators.py; генерация не проверяет каталог повторно. Bulk-записи требуют явной валидации до вызова ORM.

## Состояние комнаты и правила доступа

- Ключ `bunker:v2:room:<code>`: schema_version, room_id (код), instance_id (UUID жизни комнаты), revision, round_id, host_player_id, scenario, players, записи обработанных команд. Старый формат Redis не читается.
- Player: UUID, nick, joined_at, is_eliminated, attributes[type] = {value, is_revealed}; сведения о текущих соединениях хранятся отдельно от игровой карточки внутри документа.
- Session хранит `bunker_player_id`, `bunker_room_code`, `bunker_nick` и после первого успешного WS-входа `bunker_room_instance_id` (сохранить session явно через async-safe вызов). Nick из cookie больше не используется для прав. Код комнаты нормализуется в верхний регистр, 4–25 ASCII букв/цифр; ник — 1–32 символа после trim, кириллица допустима. Коллизии ников сравниваются после casefold.
- `RoomRepository.create_or_join(...)` атомарно назначает первого host. Первый вход после POST формы допускает создание комнаты; reconnect с сохранённым instance_id требует существования той же комнаты. Истёкшая или заново созданная под тем же кодом комната даёт ROOM_EXPIRED до явного повторного входа через форму. `mutate(room_id, actor_id, request_id, expected_revision, operation)` проверяет права и версию, применяет операцию и пишет документ через WATCH/MULTI/EXEC; ограниченные повторы конфликта, затем `CONFLICT`.
- Генерация/обмен/замена записываются целиком; все данные сначала подготовить, затем commit. Отсутствие кандидатов не должно очищать старые карточки.
- `request_id` — UUID; последние 100 результатов изменяющих команд на комнату привязаны к actor_id. Повтор той же команды возвращает прежний результат до проверки revision, без повторного обмена/генерации. Тот же id с другим payload — `REQUEST_ID_REUSED`.
- Отключение удаляет соединение, но не карточку/роль. Несколько вкладок учитываются независимо. Ping каждые 25 секунд, lease соединения 75 секунд; проверка leases не раскрывает карточки и не меняет игровую revision при обычном продлении.
- Активность продлевает TTL всего документа на 7200 секунд; исчезновение последнего соединения не стирает комнату. reconnect восстанавливает сессию и снимок, истёкшая комната даёт `ROOM_EXPIRED`.
- `project_room(room, viewer_id) -> RoomSnapshot` всегда содержит сценарий, список игроков/статусы, публичную таблицу и полную карточку viewer. В публичных закрытых ячейках `value: null` даже для собственной строки; личные значения существуют только в self.
- Админские права проверяются на сервере при каждой операции, по текущему host_player_id. Player IDs проверяются на принадлежность текущей комнате. Host не получает полных карточек остальных.

## Черновик HTTP и WebSocket v1

HTTP: `GET/POST /bunker/hub` (вход/создание сессии, CSRF); `GET /bunker/lobby` (страница текущей комнаты). Сохранить пути; исправить имя `bunber_hub` на `bunker_hub` во всех ссылках. WS: `/ws/bunker/<room_code>/`, соединение разрешено только для комнаты из серверной сессии. Origin validation включить для bunker-маршрута, не меняя поведение voice/game.

Конверт изменяющей команды:

```json
{"version":1,"type":"attribute.replace","request_id":"<uuid>","expected_revision":12,"payload":{"player_id":"<uuid>","attribute_type":"profession","value":""}}
```

| type | payload | Кто | Результат |
|---|---|---|---|
| `room.get` | `{}` | Участник | Персональный room.state |
| `room.ping` | `{}` | Участник | room.pong; продление активности |
| `round.generate` | `{}` | Host | Новые карточки всем и сценарий, все закрыты, все возвращены |
| `attribute.swap` | `player_ids: [id1,id2], attribute_type` | Host | Обмен двух разных участников, раскрытость остаётся на местах |
| `attribute.replace` | `player_id, attribute_type, value` | Host | trim(value) пусто → взвешенная генерация того же типа; иначе буквальный текст |
| `player.set_eliminated` | `player_id, is_eliminated: bool` | Host | Явная установка статуса |
| `attribute.set_revealed` | `attribute_type, is_revealed: bool` | Владелец | Открыть/закрыть своё поле |

`value` обязателен и является строкой; null/пропущенное поле — ошибка. Максимум 4000 символов. `room.get`/`room.ping` имеют request_id, но не expected_revision. До начала раунда обмен/замена/раскрытие/выбывание возвращают `ROUND_NOT_STARTED`.

Ответы:

```json
{"version":1,"type":"command.ok","request_id":"<uuid>","revision":13}
{"version":1,"type":"command.error","request_id":"<uuid-or-null>","error":{"code":"FORBIDDEN","message":"Действие доступно только администратору.","fields":{}}}
```

После подключения и успешной мутации клиент получает:

```json
{
  "version": 1,
  "type": "room.state",
  "revision": 13,
  "payload": {
    "room_id": "ABCD",
    "round_id": "<uuid-or-null>",
    "host_player_id": "<uuid>",
    "attribute_types": [{"value":"profession","label":"Профессия"}],
    "scenario": {"name":"Метеорит","text":"Подготовленный общий текст"},
    "players": [{"id":"<uuid>","nick":"Игрок","is_online":true,"is_eliminated":false}],
    "board": [{"player_id":"<uuid>","attributes":{"profession":{"value":null,"is_revealed":false}}}],
    "self": {"player_id":"<uuid>","is_host":true,"attributes":{"profession":{"value":"Врач, стаж 12 лет","is_revealed":false}}}
  }
}
```

Пример сокращён до одного типа; в реальном снимке все десять. До запуска scenario/round_id = null, attributes = {}. Внутренние Redis-поля/аргументы/веса не отправляются. Channels group message несёт только сигнал изменения комнаты, без приватных значений; каждый consumer перечитывает состояние и строит свою проекцию. Клиент применяет только снимки с revision не ниже текущей; ответ room.get может нести request_id запроса.

Ошибки: `INVALID_JSON`, `INVALID_MESSAGE`, `UNSUPPORTED_VERSION`, `UNKNOWN_COMMAND`, `FORBIDDEN`, `PLAYER_NOT_FOUND`, `NICK_TAKEN`, `INVALID_ATTRIBUTE_TYPE`, `ROUND_NOT_STARTED`, `NO_CANDIDATES`, `INVALID_TEMPLATE`, `REVISION_CONFLICT`, `REQUEST_ID_REUSED`, `CONFLICT`, `ROOM_EXPIRED`, `SERVICE_UNAVAILABLE`. Некорректный JSON не обрывает рабочее соединение; необработанные ошибки логируются без утечки скрытых значений. После stale revision клиент получает свежий снимок и предлагает повторить действие; случайные/изменяющие команды автоматически не переигрываются при reconnect.

## Task 1: Подготовить безопасный каркас

**Files:** `.gitignore`, `common/redis.py`, `bunker/{consumers,views,urls,routing,admin}.py`, два HTML и текущие static, `bunker/tests/{__init__,settings,urls,test_smoke}.py`.

**Interfaces:** сохраняются HTTP/WS-пути и имя приложения `bunker`; страница входа больше не зависит от game.UserSetting.

- [x] Повторить git status и проверить refs/heads/bunker. Сохранить копию SQLite и локальных миграций вне удаляемых путей; перейти на существующую bunker без force/reset.
- [x] Восстановить рабочее Python-окружение для ветки: Python 3.11.9 установлен локально, создана .venv-bunker; старое .venv сохранено.
- [x] Убрать вызов flushdb из `common/redis.py`, сохранив публичный API. Добавить проверку `test_redis_constructor_never_flushes_database` с mock Redis и `flushdb.assert_not_called()`; включить её в изолированный запуск.
- [x] Ввести тестовые настройки только для bunker и необходимых Django apps, SQLite в памяти и in-memory Channels. Так тесты не запускают ready() из game/voice. Подмена RoomRepository будет нужна при его появлении в Task 3, текущая WS-заготовка к хранилищу не обращается.
- [x] Удалить старую игровую логику consumer/JS и кражу; оставить подключаемые страницы/маршруты и форму входа. Модели изменять только в следующей задаче вместе с миграциями.
- [x] Проверить `test_hub_renders`, `test_lobby_requires_session`, импорт routing и отсутствие обращения к живому Redis при импорте.

Проверка: `python manage.py test bunker.tests.test_smoke --settings=bunker.tests.settings` → 10/10 PASS; Django check и pip check успешны. Браузер: вход/ошибка/reload/anonymous redirect/375px — PASS. Остальные приложения остаются в основных settings/urls/ASGI; SHA256 SQLite и файлы миграций не изменились. Результат — запускаемый каркас, временно без игровых операций. Инструкция: [step-1.md](../../bunker/step-1.md). Пользователь принял шаг 1 и запросил контрольный коммит `refactor: reset bunker application skeleton`.

## Task 2: Справочники, миграции и взвешенная генерация

**Files:** `bunker/{models,admin}.py`, `bunker/utils/{enums,validators,generation,exceptions}.py`, `bunker/migrations/*`, `.gitignore`, `bunker/tests/test_migrations.py`; удалить `bunker/stub.py`. По замечанию пользователя `test_models.py` и `test_generation.py` удалены после исходной проверки.

**Interfaces:** модели/подписи/сигнатуры из раздела «Модели и генератор».

- [x] Сверить на копии БД таблицы и django_migrations с локальными 0001–0004. Проверить каждый dependency; включить подтверждённые исходные миграции в Git общим исключением `!**/migrations/*.py`. Не генерировать вторую 0001 поверх применённой схемы.
- [x] Добавить следующую миграцию: RenameField, расширение enum-кода, преобразование кодов l/y/t/p/h/e/f/i/b/a, преобразование JSON `{min_value,max_value}` → range и `{choices}` → select. JSON-строку распарсить один раз, dict принять напрямую, null → {}. Неисправимые записи перечислить по id и остановиться до изменения схемы/данных; исправление выполнять явно на копии.
- [x] Сохранить существующие id/веса/названия. Удалить tags/Tag штатной миграцией, добавить Scenario и ограничения. Нулевые веса не превращать молча в положительные; для демонстрации предназначен отдельный seed.
- [x] Написать тесты валидатора, выбора с весами, готовой строки и полного персонажа; затем реализовать общий форматтер и генератор без рекурсивного fallback.
- [x] Проверить admin list_filter по типу, отображение веса и понятные ошибки JSON/шаблонов при сохранении.

Примеры ключевых утверждений тестов:

```python
# test_literal_template / test_range_single_value
assert render_template("Врач", {}, rng=Random(1)) == "Врач"
assert render_template("{years}", {"years": {"gap_type": "range", "min": 7, "max": 7}}, rng=Random(1)) == "7"
# test_character_is_complete: при заполненном справочнике
assert set(generate_character(rng=Random(1))) == set(CharacterAttributeType.values)
```

Исходные проверки покрывали кандидатов и веса `[1, 9]` через внедрённый rng, пустой каталог и неверные шаблоны. Соответствующие файлы тестов удалены по запросу пользователя. Сохранённые MigrationExecutor-проверки покрывают чистую установку и переход с 0004 с сохранением id/weight/форматирования.

Проверка после замечаний: оставшийся набор `bunker.tests` → 14/14 PASS; `makemigrations bunker --check --dry-run` → No changes detected; Django check и Ruff E/F/I нового кода PASS. Миграция копии рабочей БД сохранила все 11 id/названий/весов и дала персонажа из 10 характеристик. Субагент проверил исправление двух багов частичного save/update_fields. Рабочая БД не изменена. [Инструкция валидации](../../bunker/step-2.md). Task 2 включён в принятый коммит `dd179ce`.

## Task 3: Состояние и игровые операции

**Files:** `bunker/consumers.py`, `bunker/utils/{commands,types,state,projections,exceptions}.py`, `sudoku/settings.py`, `docs/bunker/step-3.md`. По замечаниям пользователя сервис заменён методами consumer, а утилитарные файлы перенесены в utils. Проверки выполнены временными скриптами на отдельном Redis; постоянные тестовые файлы в этом шаге не добавлялись.

**Interfaces:** асинхронные `RoomRepository.get(room_id)`, `create_or_join(...)`, `mutate(...)`; `BunkerConsumer.join_room/snapshot/ping_room/leave_room/execute_command`. Идентификаторы участника/экземпляра/соединения берутся из контекста consumer; диспетчер выбирает обработчик по имени команды. Чистый синхронный `project_room(room, viewer_id)` возвращает персональный снимок. Генератор ORM вызывается через database_sync_to_async. Точные сигнатуры и примеры — [step-3.md](../../bunker/step-3.md).

- [x] Реализовать lazy Redis-подключение с собственным namespace/config, один документ, CAS, TTL, revision, журнал последних request_id; без общего RedisClient и без сетевых операций на импорте.
- [x] Реализовать первый вход/reconnect, учёт соединений и сохранение игрока после disconnect. Первый host определяется в той же атомарной записи, что добавляет игрока.
- [x] Проверить истечение комнаты и повторное использование кода: старый instance_id не создаёт комнату и не присоединяет игрока к новой автоматически.
- [x] Реализовать генерацию раунда/карточки позднего участника, swap, replace, set_eliminated, set_revealed по спецификации; проверки прав и принадлежности игроков выполняются в обработчиках consumer.
- [x] Реализовать персональную проекцию, включая пустое состояние до генерации.
- [x] Проверить атомарность при ошибке генерации, при конкурентных командах и повторе request_id; отсутствие второго host при одновременном входе. Redis-интеграцию запускать на выделенном экземпляре, а не на БД приложения.

Проверено: после swap меняются значения, а `is_revealed` каждого участника прежний; replace с `"   "` вызывает генератор того же типа; не-host получает FORBIDDEN без записи; повтор swap с тем же request_id не меняет результат повторно. Чужие закрытые значения отсутствуют в сериализованном JSON, в том числе у host.

Проверка: 26 интеграционных групп на временном Redis 7:16379/SQLite — PASS; оставшиеся 14 тестов — PASS. Субагент подтвердил исправление CAS-конфликтов при чтении и обработки некорректного Unicode; повторные 20+20 параллельных снимков — PASS. После архитектурных замечаний дополнительно прошли 15 групп проверки. Временные артефакты убраны. [Результат и инструкция](../../bunker/step-3.md). Task 3 принят и включён в коммит `dd179ce`.

## Task 4: Вход, WebSocket и контракт

**Files:** `bunker/{forms,views,consumers,routing}.py`, `bunker/utils/{protocol,sessions}.py`, `docs/bunker/websocket.md`, обновлённый `bunker/tests/test_smoke.py`. Существующий AuthMiddlewareStack в sudoku/asgi.py не потребовал изменений; Origin установлен только на bunker route. WS-интеграция выполнена временным скриптом, новые постоянные тестовые файлы не добавлялись.

**Interfaces:** таблица команд/ответов v1 из этого плана; receive consumer выбирает зарегистрированный обработчик, ORM обёрнут database_sync_to_async; nick не является идентификатором доступа. Вспомогательный protocol размещается в bunker/utils, как остальные утилиты.

- [x] Реализовать форму с русскими ошибками и серверную сессию; разрешить кириллицу в нике, проверить код комнаты. В HTTP не копировать прежнюю проверку через UserSetting.
- [x] Описать финальную JSON-схему сообщений и примеры в `docs/bunker/websocket.md`; один список допустимых команд используется диспетчером.
- [x] Реализовать connect/get/ping/receive/disconnect, Origin/session validation и ограничение сообщения 16 KiB; отправку command.ok/error и персональных room.state.
- [x] Отправлять group notification только после успешного commit. Не помещать полное приватное состояние в общее событие. При сбое рассылки сохранённое состояние восстанавливается room.get/reconnect.
- [x] Проверить через Channels WebsocketCommunicator: два игрока, обход UI прямой командой, чужая комната, испорченный JSON, неверная версия/enum, пустая замена, повтор запроса, reconnect и истечение комнаты.

Проверка: 21 группа WebsocketCommunicator + отдельный Redis/SQLite PASS; 14 оставшихся smoke/миграционных тестов PASS; Django check/schema check/Ruff PASS. Сессии и Origin проверены через настоящий middleware. Одна команда даёт одинаковую публичную часть всем и разные приватные карточки владельцам. [Контракт и результат](../../bunker/websocket.md). Task 4 ожидает валидации, коммит пока не создан.

## Task 5: Две страницы и совместная работа клиента с сервером

**Files:** `bunker/templates/bunker/{hub,lobby}.html`, `bunker/static/bunker/js/{socket,room}.js`, CSS; удалить старый `bunkerWebsocket.js`.

**Interfaces:** клиент строит UI только из room.state; перечень типов/подписей получает от сервера; изменение через команды v1, а не самостоятельную генерацию.

- [ ] Вход: ник/код, русские подписи, ошибки рядом с полями. Лобби: код/статус подключения, общий сценарий, личная таблица с раскрытием, общая таблица игроков.
- [ ] Админ-панель: «Новая игра», два игрока + тип для обмена, игрок + тип + значение для замены с подсказкой «Оставьте пустым для случайного значения», «Выбыл / Вернуть».
- [ ] socket.js: UUID запросов, version/revision, обработка ok/error/state, ping, reconnect с задержкой, запрос нового снимка. На разрыве блокировать мутации; не переотправлять их автоматически.
- [ ] room.js: один актуальный снимок и полная перерисовка соответствующих таблиц. Строки выводить textContent, без вставки пользовательского HTML. Не хранить секретные чужие значения в DOM/localStorage.
- [ ] Добавить состояния до генерации, ошибку пустого справочника, потерю связи, истёкшую комнату. Выбывший — серый плюс текстовый статус, не только цвет. На узком экране общая таблица прокручивается по горизонтали.
- [ ] Пройти сценарий в двух независимых браузерных контекстах: вход, генерация, раскрытие, обмен, ручная/пустая замена, выбыл/вернуть, новая игра, обновление страницы, вторая вкладка. Проверить сетевые payload на отсутствие закрытых чужих значений.

Приёмка: каждый результат виден обоим игрокам без reload; у не-host нет админского меню; 375 px и desktop без обрезанных кнопок; ошибки видны пользователю. Во время реализации выбрать доступный browser harness (Playwright tool или локальный runner); не вводить отдельный сборщик только ради двух страниц. Коммит: `feat: rebuild bunker lobby interface`.

## Task 6: Демоданные, запуск и итоговая проверка

**Files:** `bunker/data/demo.json`, `bunker/management/{__init__,commands/__init__,commands/seed_bunker}.py`, `bunker/tests/test_seed.py`, `bunker/tests/redis_settings.py`, `docs/bunker/README.md`, `Makefile`.

**Interfaces:** `python manage.py seed_bunker [--dry-run]`; схема seed использует поля новых моделей, естественный ключ Parameter `(attribute_type,name)` и Scenario `name`.

- [ ] Подготовить минимум 3 шаблона на каждый из 10 типов и 3 сценария: статические строки, range, select, несколько пропусков и разные положительные веса. Примеры: профессия со стажем, здоровье с ограничением, предметы в рюкзаке, срок изоляции в сценарии.
- [ ] Реализовать загрузку: проверить весь файл теми же валидаторами, затем `transaction.atomic` + update_or_create; `--dry-run` ничего не пишет. Не удалять записи, которых нет в seed; выводить created/updated/unchanged. Сломанный набор откатывается целиком.
- [ ] Проверить `test_seed_covers_every_type`, `test_seed_is_idempotent`, `test_seed_dry_run_does_not_write`, `test_invalid_seed_is_atomic`, `test_seed_preserves_custom_records`.
- [ ] Документировать выделенную тестовую Redis-конфигурацию: отдельный процесс/порт и namespace, запрет flushdb; интеграционные state-тесты через `--settings=bunker.tests.redis_settings`. Базовые тесты с подменённым репозиторием не выдавать за проверку Redis CAS.
- [ ] Добавить Makefile target `seed-bunker`; README: установка, резервная копия и миграции, загрузка, запуск ASGI/Redis, вход в два браузера, тесты и известное ограничение отсутствия автоматической передачи host.
- [ ] На чистой тестовой БД выполнить migrate + seed дважды + генерацию; отдельно проверить миграцию копии существующей БД. Выполнить полный набор bunker-тестов и браузерный сценарий.
- [ ] Smoke-check основных URL и WS-маршрутов game/voice в изолированной копии окружения; рабочую БД не использовать из-за существующих ready() других приложений.

Команды (после восстановления Python и создания тестовых настроек):

```text
python manage.py check --settings=bunker.tests.settings
python manage.py makemigrations bunker --check --dry-run --settings=bunker.tests.settings
python manage.py test bunker.tests --settings=bunker.tests.settings
python manage.py test bunker.tests.test_state --settings=bunker.tests.redis_settings
```

Для демо на специально подготовленной БД: `python manage.py migrate`, `python manage.py seed_bunker --dry-run`, `python manage.py seed_bunker` (повторный запуск не меняет число записей). У обычных manage.py-команд основные settings пока запускают ready() game/voice: до выполнения на пользовательской БД отдельно оценить/устранить эти существующие побочные эффекты, не включать массовую переделку других приложений в bunker.

Коммит: `feat: add bunker demo data and setup guide`.

## Порядок и конечный критерий

Выполнять задачи 1 → 2 → 3 → 4 → 5 → 6. Seed-данные из задачи 6 можно подготовить после задачи 2 для ручной проверки, сохранив её критерии приёмки. Переход к следующей задаче — после соответствующих проверок; зелёные проверки повторять только после затрагивающих их изменений.

Весь проект готов, когда на чистой БД после migrate/seed два игрока проходят весь сценарий из спецификации, проверены права/скрытые поля/reconnect/атомарность, существующие данные мигрируются на копии и game/voice остаются подключены. Сейчас выполнены Task 1–4; Task 4 ожидает валидации, следующие задачи не начаты.
