# Сервис бронирования переговорок

Backend-сервис на **FastAPI + PostgreSQL**. Сотрудники бронируют переговорки, администратор их создаёт.
Контракт ядра описан в `openapi.yaml` и не менялся. Собственное расширение — **оборудование переговорок** —
добавлено в тот же `openapi.yaml` отдельными путями и схемами (тег `equipment`).

## Что умеет

- Выдача токена по логину и паролю (`POST /auth/token`).
- Переговорки: список с пагинацией и фильтром, просмотр, создание (только admin), свободные интервалы на дату.
- Брони: создание, просмотр, список с фильтрами/сортировкой/пагинацией, подтверждение, отмена.
- Правила: полуоткрытые интервалы, непересечение (гарантирует БД), длительность 15 мин – 8 ч, начало кратно
  15 минутам, только будущее, только рабочие дни, не больше 5 активных броней, идемпотентное создание.
- Автоотмена неподтверждённых броней: фоновая задача раз в 30 секунд находит брони в статусе `pending`
  старше 15 минут и отменяет их. Задача запускается при старте приложения и корректно останавливается при выключении.
- Если производственный календарь недоступен, сервис работает дальше (пн–пт рабочие, `calendar_data_stale = true`).
- **Расширение:** справочник оборудования (проектор, доска, ВКС), привязка к переговорке, поиск переговорок по
  оборудованию; нельзя удалить оборудование, пока у его переговорок есть активные брони (409).

## Технологический стек

| Технология | Назначение |
| --- | --- |
| Python 3.12 | основной язык |
| FastAPI | HTTP API |
| PostgreSQL 16 | хранение данных, ограничение непересечения броней |
| SQLAlchemy 2.x (async) + asyncpg | асинхронный доступ к БД |
| Alembic | миграции |
| Pydantic, pydantic-settings | валидация данных и настройки из окружения |
| PyJWT | токены доступа |
| httpx (AsyncClient) | вызовы производственного календаря |
| Docker, Docker Compose | контейнеризация и запуск одной командой |
| pytest, pytest-asyncio | тесты |

## Расширение: оборудование переговорок

| Метод и путь | Что делает | Доступ |
| --- | --- | --- |
| `GET /equipment` | список оборудования | любой пользователь |
| `POST /equipment` | добавить оборудование (409, если название уже есть) | admin |
| `DELETE /equipment/{id}` | удалить (409, если у его переговорок есть активные брони) | admin |
| `PUT /resources/{id}/equipment/{equipment_id}` | привязать к переговорке (409, если она неактивна) | admin |
| `GET /equipment/{id}/resources` | найти переговорки с этим оборудованием | любой пользователь |

## Быстрый старт (Docker)

```bash
cp .env.example .env          # при желании поменяйте пароли и SECRET_KEY
docker compose up -d --build  # сервис + PostgreSQL + заглушка календаря
curl http://localhost:8000/api/v1/health
```

Миграции применяются автоматически при старте контейнера `api`. Документация API: http://localhost:8000/docs

Тестовые пользователи (создаёт миграция): `alice / alice-secret`, `bob / bob-secret` (сотрудники),
`admin / admin-secret` (администратор).

### Пример запросов

```bash
# получить токен
curl -X POST http://localhost:8000/api/v1/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","password":"alice-secret"}'

# список переговорок (подставьте токен из ответа выше)
curl http://localhost:8000/api/v1/resources \
  -H "Authorization: Bearer <access_token>"
```

В Windows PowerShell команду `curl` лучше заменить на `curl.exe`, иначе PowerShell вызовет свою одноимённую команду с другим синтаксисом. Проще всего пробовать запросы через http://localhost:8000/docs.

## Тесты

```bash
pip install -r requirements-dev.txt
docker compose up -d

# приёмочные тесты (комплект задания лежит в tests/acceptance)
BASE_URL=http://localhost:8000/api/v1 CALENDAR_STUB_URL=http://localhost:9000 pytest tests/acceptance -v
# собственные тесты (15 штук, из них 6 на расширение)
BASE_URL=http://localhost:8000/api/v1 pytest tests/own -v
```

В Windows PowerShell:

```powershell
$env:BASE_URL="http://localhost:8000/api/v1"
$env:CALENDAR_STUB_URL="http://localhost:9000"
python -m pytest tests -v
```

Результат последнего прогона (19.12.2026): приёмочные тесты — 43 passed, собственные — 15 passed.

Все тесты работают по HTTP, ни один не обращается в интернет (календарь — заглушка `stub_calendar/`).

## Запуск без Docker

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # DATABASE_URL должен указывать на вашу PostgreSQL
alembic upgrade head
uvicorn stub_calendar.main:app --port 9000 &           # заглушка календаря
uvicorn app.main:app --port 8000
```

## Настройки (переменные окружения)

| Переменная | Назначение | По умолчанию |
| --- | --- | --- |
| `DATABASE_URL` | строка подключения (`postgresql+asyncpg://...`) | обязательна |
| `SECRET_KEY` | ключ подписи токенов | обязательна |
| `CALENDAR_BASE_URL` | адрес производственного календаря (`https://isdayoff.ru` в бою) | обязательна |
| `BUSINESS_TZ` | пояс, в котором считаются «рабочий день» и «сутки» | `Europe/Moscow` |
| `PENDING_TTL_MINUTES` | через сколько минут отменяется неподтверждённая бронь | `15` |
| `MAX_ACTIVE_BOOKINGS` | лимит активных броней сотрудника | `5` |

Остальные (тайм-ауты календаря, интервал фоновой задачи) — в `app/config.py`.

## Устройство проекта

```
app/
  main.py            сборка приложения, lifespan: клиент календаря и фоновая задача
  config.py          настройки (pydantic-settings)
  routers/           HTTP: разбор запроса, вызов сервиса, формирование ответа
  services/          бизнес-правила; ничего не знают про HTTP
  repositories/      запросы к БД (SQLAlchemy); commit не делают
  uow.py             «единица работы»: одна транзакция на сценарий
  models.py          таблицы
  schemas.py         схемы запросов и ответов (разные)
  errors.py          доменные ошибки
  error_handlers.py  единственное место перевода ошибок в HTTP-коды и формат ErrorResponse
  security.py        пароли (PBKDF2) и токены (JWT)
  deps.py            зависимости FastAPI: текущий пользователь, сборка сервисов
alembic/versions/    миграции (0001 — схема, ограничение непересечения, сид; 0002 — оборудование)
stub_calendar/       заглушка производственного календаря
tests/acceptance/    приёмочные тесты из комплекта задания
tests/own/           собственные тесты
DECISIONS.md         журнал решений
```

Решения и компромиссы подробно описаны в [DECISIONS.md](DECISIONS.md).
