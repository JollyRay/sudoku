# Бункер

Две страницы, Django-сессия и WebSocket v1. Первый вошедший — ведущий. Сценарий общий, карточка личная; чужие закрытые значения сервер не передаёт. Контракт сообщений: [websocket.md](websocket.md), интерфейс: [step-5.md](step-5.md).

## Локальный запуск

Python 3.11 и зависимости из корневого `requirements.txt`. В репозитории подготовлено окружение `.venv-bunker`; старое `.venv` на этой машине ссылается на отсутствующий Python. Все команды выполняются из корня проекта.

Для отдельного запуска предусмотрены `bunker.settings` и `bunker.asgi`. Они подключают только bunker и встроенные приложения Django, используют отдельную `bunker.sqlite3` и сохраняют обычные пути `/bunker/hub`, `/bunker/lobby`, `/admin/`. Основной `sudoku.asgi` и остальные игры не изменены.

Это также позволяет выполнять migrate/seed без существующих побочных эффектов `game.apps.GameConfig.ready()` и `voice.apps.VoiceConfig.ready()`: при обычном запуске проекта они удаляют свои лобби. Не используйте основные settings для подготовки рабочей БД без учёта этого поведения.

Пример PowerShell:

```powershell
python -m venv .venv-bunker
.venv-bunker\Scripts\python.exe -m pip install -r requirements.txt
# SECRET_KEY можно задать в .env или окружении; используйте собственное случайное значение.
$env:SECRET_KEY = '<ваш случайный секрет>'
$env:BUNKER_DEBUG = 'True'
$env:BUNKER_ALLOWED_HOSTS = 'localhost,127.0.0.1'
$env:BUNKER_REDIS_URL = 'redis://127.0.0.1:6379/2'
$env:BUNKER_CHANNEL_REDIS_URL = 'redis://127.0.0.1:6379/0'
docker run --rm -d --name bunker-redis -p 127.0.0.1:6379:6379 redis:7-alpine
.venv-bunker\Scripts\python.exe manage.py migrate --settings=bunker.settings
.venv-bunker\Scripts\python.exe manage.py seed_bunker --dry-run --settings=bunker.settings
.venv-bunker\Scripts\python.exe manage.py seed_bunker --settings=bunker.settings
.venv-bunker\Scripts\python.exe manage.py runserver 127.0.0.1:5678 --settings=bunker.settings
```

Если Redis уже работает, новый контейнер не нужен. `runserver` использует Daphne (первый элемент INSTALLED_APPS), обслуживает WebSocket и локальную статику при DEBUG=True. Откройте `http://127.0.0.1:5678/bunker/hub` в двух независимых профилях/браузерах, задайте разные имена и один код. Ведущий начинает игру, игрок открывает поле; обоим видна общая таблица. Проверьте обмен, замену (пустое значение — случайное), выбывание/возврат и перезагрузку.

Для размещения используйте `BUNKER_DEBUG=False`, собственные SECRET_KEY/допустимые хосты, HTTPS/WSS и сервер статики после `collectstatic`. ASGI callable — `bunker.asgi:application`. Daphne сам не раздаёт static в этом режиме. У standalone DB переопределяется путь через `BUNKER_DATABASE`; настройка не меняет `db.sqlite3` проекта по умолчанию.

## Каталог

`bunker/data/demo.json`: 30 характеристик (три на каждый тип) и три сценария с разными весами, статическими строками, `range` и `select`.

```text
python manage.py seed_bunker --settings=bunker.settings
python manage.py seed_bunker --file path/to/catalog.json --dry-run --settings=bunker.settings
make seed-bunker
```

Файл — JSON-объект с массивами `parameters` и `scenarios`. Атрибут: `attribute_type`, `name`, `arguments`, `weight`. Сценарий: `name`, `template`, `arguments`, `weight`. `id` не импортируется. Вес — целое число ≥ 0, ноль исключает шаблон из генерации. Типы и формат пропусков описаны в [step-2.md](step-2.md).

Весь файл проверяется до записи. Дубли ключей JSON, повторные естественные ключи, неизвестные поля, неверные шаблоны и аргументы отклоняются. Сохранение — одна транзакция; любая ошибка откатывает набор. Естественные ключи: `(attribute_type, name)` и имя сценария. Совпавшая запись обновляет аргументы/вес/текст; отсутствующие в файле пользовательские записи не удаляются. Изменение имени создаёт новую запись, старую нужно отключить весом 0 или удалить через admin. Вывод: `created`, `updated`, `unchanged`; `--dry-run` показывает предполагаемые изменения, не сохраняя их. На пустой БД результат 33/0/0, повторный запуск — 0/0/33.

## Существующая БД

Сделайте согласованную резервную копию SQLite перед миграцией; при работающем приложении используйте SQLite backup API, а не копирование открытого файла. Задайте `BUNKER_DATABASE` абсолютным путём к **копии**, выполните `migrate --settings=bunker.settings` и `seed_bunker --dry-run --settings=bunker.settings`, проверьте результат. Миграция 0005 сохраняет id/name/weight старых Parameter, переводит JSON/enum и удаляет только старые Tag bunker. Если старые данные невалидны, миграция выдаёт ошибку до изменения схемы: исправьте их на копии и повторите. После проверки можно подготовить выбранную рабочую БД. Основная БД в процессе разработки не мигрировалась и не наполнялась.

## Проверки и ограничения

```text
python manage.py check --settings=bunker.settings
python manage.py makemigrations bunker --check --dry-run --settings=bunker.tests.settings
python manage.py test bunker.tests --settings=bunker.tests.settings
```

Существующий набор — 14 smoke/миграционных тестов. Интеграционные проверки выполняются отдельно с реальным Redis на **выделенном процессе/порту**, временной SQLite и уникальными room codes; запрет `flushdb`/`flushall`, удаляются только созданные проверкой ключи либо весь выделенный контейнер. Состояние комнат использует namespace `bunker:v2:room:`, standalone Channels — `bunker-channels`. Временные проверочные файлы удаляются после прогона; постоянные тесты генерации/моделей не возвращены по просьбе пользователя. Базовый тестовый in-memory channel layer не заменяет проверку Redis CAS.

Состояние комнат живёт в Redis: TTL 2 часа активности, lease соединения 75 секунд, ping 25 секунд. Переподключение сохраняет карточку, запросы автоматически не повторяются; новый снимок восстанавливает пропущенные события. Истёкшая комната требует повторного входа. Автоматической передачи роли ведущего нет. Вторая вкладка одной сессии — тот же игрок. Каталог хранится в SQLite, состояние раунда независимо от последующего изменения шаблонов.
