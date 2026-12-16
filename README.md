# Генерация видео через ProxyAPI + Veo 3.1 Fast (Telegram Bot)

Проект генерирует видео через ProxyAPI (`google/veo-3.1-fast`) и отправляет результат в Telegram.

## Возможности

- Пошаговый сценарий в чате: `prompt -> параметры -> запуск`
- Кнопки выбора `seconds / model / size`
- В Telegram добавлен выбор `reference_type` (`asset/style`) в настройках провайдера
- Опциональный один референс-кадр (image-to-video, первый кадр)
- Провайдер генерации: `veo` (Veo 3.1 Fast через ProxyAPI `/v1/videos`)
- Прогресс генерации в Telegram
- Отправка готового `video.mp4` в чат
- Если готовое видео не удалось скачать, «Повторить» забирает тот же ролик без нового списания
- Показ стоимости генерации:
  - точной (через метод баланса ProxyAPI),
  - или оценочной (если у ключа нет доступа к балансу)
- Единая кредитная система по пользователям (bot + web)
- Админ-управление кредитами: команды и кнопочная панель

## Что нового (MVP UX)

- `/start` показывает быстрый сценарий и inline-кнопки: `Генерировать в боте` / `Открыть веб`.
- В `/start` добавлено приветствие и быстрый выбор режима работы (бот/веб).
- Команда `/web` отправляет персональную ссылку с автоподстановкой `client_token` (если токена нет — бот создаст его автоматически).
- В web `client_token` можно передать в URL (`?client_token=...`): токен сохраняется в `localStorage`, затем убирается из адресной строки.

## Установка

```bash
pip install -r requirements.txt
```

## Настройка `.env`

Минимум (общий):

```env
PROXYAPI_KEY=...
TELEGRAM_BOT_TOKEN=...
```

### Режим `telegram_bot.py` (основной чат-бот)

```env
TELEGRAM_ALLOWED_CHAT_ID=123456789
TELEGRAM_ADMIN_CHAT_IDS=123456789

DEFAULT_MODEL=google/veo-3.1-fast
DEFAULT_SECONDS=4
DEFAULT_SIZE=1280x720
POLL_INTERVAL=3
TELEGRAM_UPLOAD_TIMEOUT=600

PROXYAPI_VIDEO_MODEL=google/veo-3.1-fast
VEO31_PRICE_PER_SECOND_RUB=11.58

DEFAULT_NEW_CHAT_CREDITS=20
BILLING_DB_PATH=billing.db
```

### Режим `main.py` (CLI + уведомления в Telegram)

```env
TELEGRAM_CHAT_ID=123456789
```

`main.py` использует `TELEGRAM_CHAT_ID`, а если его нет — берет `TELEGRAM_ALLOWED_CHAT_ID`.

Если ботом пользуешься сам в личке, обычно можно поставить один и тот же ID:

```env
TELEGRAM_CHAT_ID=123456789
TELEGRAM_ALLOWED_CHAT_ID=123456789
TELEGRAM_ADMIN_CHAT_IDS=123456789
```

## Запуск

**Web + Telegram одной командой** (локально, Windows/macOS/Linux):

```bash
python run_mvp.py
```

На Windows можно запустить `run_mvp.bat` из корня проекта.

Production-вариант той же схемы (gunicorn на `$PORT`, fallback 5000; если один процесс падает — останавливается и второй):

```bash
python entrypoint.py
```

Если бот «молчит», а сайт открывается — проверьте доступ к Telegram API:

```bash
python diagnose_telegram.py
```

Отдельно:

```bash
python telegram_bot.py
```

Быстрая автопроверка (unit):

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

CLI-режим:

```bash
python main.py --prompt "Закат над океаном" --seconds 4 --telegram-enable
# python main.py --provider veo --prompt "..." --seconds 4 --model google/veo-3.1-fast
```

Веб-интерфейс (Flask):

```bash
python app.py
```

После запуска открой `http://localhost:5000` (или порт из `$PORT`).

Авто-очистка для веб-задач настраивается через `.env`:

```env
WEB_TASK_RETENTION_HOURS=168
WEB_CLEANUP_INTERVAL_SECONDS=600
```

Пробный доступ (trial) без оплаты:

```env
TRIAL_ENABLED=1
TRIAL_FREE_GENERATIONS=3
```

## Команды бота

- `/start`, `/help`
- `/web` — открыть web с уже подставленным `client_token`
- `/status`
- `/myid`
- `/credits`
- `/trial` — остаток бесплатных генераций
- `/buy`
- `/paycheck`
- `/admin [chat_id]` - кнопочная админ-панель кредитов
- `/add_credits <chat_id> <amount>` - админ-команда
- `/set_credits <chat_id> <amount>` - админ-команда
- `/set_web_token <chat_id> <token>` - привязать web token к пользователю
- `/remix` — для Veo 3.1 Fast не поддерживается (кредиты не списываются)

## Flask API роуты

- `POST /generate` - запускает задачу и возвращает `task_id`
- `GET /providers` - возвращает capabilities провайдеров для web-формы
### Veo 3.1 Fast (основной генератор)

Генерация идёт через текущий Videos API ProxyAPI:

- `POST https://api.proxyapi.ru/v1/videos`
- модель по умолчанию `google/veo-3.1-fast` (можно задать `PROXYAPI_VIDEO_MODEL` или `DEFAULT_MODEL`)
- длительность: `4`, `6`, `8` секунд
- разрешение по умолчанию: `720p` без звука (`generate_audio=false`)
- размеры: `1280x720` и `720x1280`
- remix не поддерживается
- один референс можно передать как первый кадр (`input_reference`)

Старые значения `sora-2` / `sora-2-pro` / `veo-3.1-generate-preview` автоматически заменяются на `google/veo-3.1-fast`.

- `GET /status/<task_id>` - возвращает статус (`queued/in_progress/completed/failed`) и прогресс
- `GET /download/<task_id>` - скачивание готового mp4
- `GET /content/<task_id>` - поток видео для встроенного плеера
- `GET /credits?client_token=...` - текущий баланс кредитов для web

Видео сохраняются на сервере в каталоге `web_videos`.
Статусы задач хранятся в SQLite-файле `web_tasks.db`, поэтому после обновления страницы и после перезапуска Flask можно запросить статус/скачивание по `task_id` (если файл видео не удален).
Старые задачи (`completed`/`failed`) и соответствующие видеофайлы автоматически удаляются по TTL.

## Независимость сервисов

`telegram_bot.py` и `app.py` работают независимо:

- можно запускать только бот,
- можно запускать только веб,
- можно запускать оба одновременно в разных процессах/терминалах,
- на Railway рекомендуется один сервис через `python entrypoint.py` (общий Volume).

## Docker (web + bot)

Сборка и запуск:

```bash
docker compose up --build -d
```

Остановка:

```bash
docker compose down
```

Логи:

```bash
docker compose logs -f web
docker compose logs -f bot
```

Важно: `web` и `bot` должны использовать общий `BILLING_DB_PATH` (в `docker-compose.yml` это уже настроено через общий volume `billing_data`).

Режим «как на Railway» (один контейнер, web+bot, данные в `/data`):

```bash
docker build -t video-generator .
docker run --env-file .env -e PORT=5000 -e DATA_DIR=/data \
  -v video-data:/data -p 5000:5000 video-generator
```

## Deploy на Railway (рекомендуемый способ)

Railway Volume можно примонтировать **только к одному сервису**. Web и bot делят `billing.db`, поэтому запускайте их **в одном сервисе**.

### 1. Один сервис, не два

Если раньше были отдельные сервисы `web` и `bot` — оставьте один (например `web`) и удалите/остановите второй. Новый деплой: один сервис из этого репозитория (Dockerfile уже запускает `python entrypoint.py`).

### 2. Volume

В сервисе: **Settings → Volumes → Add Volume**.

- Mount path: **`/data`** (обязательно этот путь)
- Railway выставит `RAILWAY_VOLUME_MOUNT_PATH=/data`

После добавления Volume сервис перезапустится. Данные в `/data` переживают redeploy; без Volume SQLite и видео живут в эфемерной файловой системе контейнера и пропадают при каждом деплое.

### 3. Start command

Если используется Dockerfile из репозитория, **Start Command можно не задавать** — в образе:

```text
python entrypoint.py
```

Супервизор стартует gunicorn и `telegram_bot.py` и **завершается, если падает любой из них** (Railway тогда перезапустит сервис).

Если Start Command задаёте вручную (Nixpacks / override):

```text
python entrypoint.py
```

Не ставьте только `gunicorn ...` или только `python telegram_bot.py` — тогда второй процесс не запустится, а Volume всё равно один.

gunicorn слушает **`$PORT`** (Railway задаёт сам), fallback `5000`.

### 4. Переменные окружения

Минимум:

```env
PROXYAPI_KEY=...
TELEGRAM_BOT_TOKEN=...
WEB_ADMIN_TOKEN=...
APP_BASE_URL=https://your-service.up.railway.app
```

Пути к данным **можно не задавать**, если Volume смонтирован в `/data`. Тогда по умолчанию:

| Файл / каталог | Путь |
| --- | --- |
| Биллинг (кредиты, токены, ledger, платежи) | `/data/billing.db` |
| Задачи web | `/data/web_tasks.db` |
| Сгенерированные видео | `/data/web_videos` |
| Референс-фото Telegram | `/data/telegram_input_refs` |
| Последняя задача Telegram (id видео ProxyAPI) | `/data/telegram_jobs.db` |

Явно то же самое (если хотите зафиксировать):

```env
DATA_DIR=/data
# или по отдельности:
# BILLING_DB_PATH=/data/billing.db
# WEB_TASKS_DB_PATH=/data/web_tasks.db
# WEB_OUTPUT_DIR=/data/web_videos
# TELEGRAM_INPUT_REF_DIR=/data/telegram_input_refs
# TELEGRAM_JOBS_DB_PATH=/data/telegram_jobs.db
```

`DATA_DIR` имеет приоритет над `RAILWAY_VOLUME_MOUNT_PATH`. Любой явный `*_PATH` / `WEB_OUTPUT_DIR` / `TELEGRAM_INPUT_REF_DIR` имеет приоритет над `DATA_DIR`.

Опционально:

```env
PORT=5000
GUNICORN_WORKERS=2
SQLITE_TIMEOUT_SEC=30
```

`GUNICORN_WORKERS=1` — самый консервативный режим для SQLite. По умолчанию `2`: включены WAL, `busy_timeout` и транзакции `BEGIN IMMEDIATE` в биллинге, чтобы два worker'а gunicorn и процесс бота могли писать в одни файлы без потери обновлений баланса.

Проверка: `GET /health` — в `checks.config` должны быть `data_dir=/data` и пути к БД под `/data`.

Если нужно перенести уже существующий `billing.db`, положите файл в Volume (`/data/billing.db`) до/сразу после первого деплоя с диском.

### 5. Два сервиса на Railway (не рекомендуется)

Два сервиса (`gunicorn` и `python telegram_bot.py`) удобны на VPS и в `docker-compose`, где том можно примонтировать к обоим. На Railway один Volume ≠ два сервиса, поэтому **общий `billing.db` так не шарится**.

Имеет смысл только если биллинг не общий (отдельные БД) — для этого проекта это не подходит. Postgres вместо SQLite был бы способом оставить два сервиса, но это отдельная миграция; для текущего масштаба проще один сервис + Volume.

## Deploy на VPS

Готовые команды: `deploy/vps-commands.md`  
Готовые systemd-юниты: `deploy/systemd/video-web.service`, `deploy/systemd/video-bot.service`

## Railway или VPS?

Railway удобен для быстрого деплоя, если web и bot крутятся **в одном сервисе** с Volume на `/data` (см. раздел выше). Два Railway-сервиса не смогут делить SQLite.

Когда переходить на VPS:

- нужен жесткий контроль затрат;
- нужны два независимых systemd-процесса на общей ФС (это уже есть в `deploy/`);
- рост нагрузки, когда SQLite + несколько писателей станет узким местом.

## Как считается списание кредитов

Ориентир: ~1 кредит за 4 секунды 720p без звука. Отдельного тарифа Pro нет.

- `4 сек` = `1` кредит
- `6 сек` = `2` кредита (округление вверх)
- `8 сек` = `2` кредита

## Единый биллинг (bot + web)

Биллинг хранится в SQLite `billing.db` (`BILLING_DB_PATH`, на Railway по умолчанию `/data/billing.db`).

- В Telegram пользователь идентифицируется по `chat_id`.
- В web пользователь идентифицируется по `client_token`.
- Связка делается админом в боте:

```text
/set_web_token <chat_id> <token>
```

После этого в web при запуске `/generate` нужно передавать этот `client_token`
(в форме есть поле `Client token`).

## Web мини-админка

Добавлен интерфейс:

- `GET /admin` — просмотр пользователей и ledger
- `POST /admin/action` — начисление/установка кредитов и установка web token
- `GET /admin/export` — выгрузка CSV (provider summary + top errors), поддерживает фильтр `user_id`

Доступ защищён переменной:

```env
WEB_ADMIN_TOKEN=change-me-admin-token
```

Открытие:

```text
https://your-domain/admin?token=WEB_ADMIN_TOKEN
```

Health-check для мониторинга:

- `GET /health` — статус сервиса (tasks DB, billing DB, providers, config) + `release_version` + `uptime_seconds`

Для контроля версий в деплое можно передавать переменную окружения:

```env
APP_VERSION=2026-02-27.1
```

## Платежи (T-Банк, опционально)

Добавлены backend endpoints для оплаты пакетов кредитов:

- `GET /payments/packages` — доступные пакеты (из `PAYMENT_PACKAGES_JSON` или defaults)
- `POST /payments/create` — создать платеж (`client_token`, `package_id`)
- `GET /payments/status/<payment_id>` — статус платежа и флаг `credits_applied`
- `GET /payments/last` — последний платеж пользователя по `client_token`
- `GET /payments/recent` — последние платежи пользователя (`limit`, по умолчанию 3)
- `POST /payments/webhook/tbank` — webhook подтверждения, идемпотентное начисление кредитов

Web UI:

- На главной странице добавлен блок покупки пакета (выбор пакета, кнопка оплаты, авто-проверка статуса).

Telegram bot:

- `/buy` — показать пакеты кредитов кнопками.
- `Проверить оплату` (кнопка) или `/paycheck` — проверить последнюю оплату и начислить кредиты при `CONFIRMED`.
- `/web` — отправить персональную ссылку на web с автоподстановкой `client_token`.
- `/start` — показывает быстрые кнопки: «Генерировать в боте» и «Открыть веб».

Локальный mock-режим для разработки:

```env
APP_ENV=dev
MOCK_PAYMENTS_ENABLED=1
APP_BASE_URL=http://127.0.0.1:5000
MOCK_PAYMENTS_TOKEN=local-mock-token
```

В этом режиме:

- реального списания денег нет;
- mock-режим включается только при `APP_ENV=dev|development|local|test`;
- `POST /payments/create` создает mock payment;
- ссылка оплаты ведет на локальную страницу `/mock-pay/<payment_id>`;
- если задан `MOCK_PAYMENTS_TOKEN`, страница `/mock-pay/*` защищается этим токеном;
- там можно вручную нажать `Подтвердить оплату` или `Отменить оплату`;
- после `Подтвердить оплату` кредиты начисляются так же, как в обычном flow.

Минимальные env:

```env
TBANK_TERMINAL_KEY=...
TBANK_PASSWORD=...
```

## Точная стоимость в рублях

Чтобы бот показывал **точную** сумму расхода, у API-ключа ProxyAPI нужно включить разрешение на метод баланса (`Запрос баланса`).

Если доступ не выдан, бот показывает оценку стоимости на основе:

- `VEO31_PRICE_PER_SECOND_RUB` (по умолчанию `11.58` ₽/сек, 720p без звука)
- запасной fallback: `SORA2_PRICE_PER_SECOND_RUB`

## Smoke checklist (перед релизом)

- `veo` text-to-video: `google/veo-3.1-fast`, `4s` / `6s` / `8s`, 720p без звука; статус, скачивание, Telegram/web.
- `veo` + `input_reference` (один кадр): проверить успешный запуск.
- Ошибка провайдера / модерация / таймаут: пользователь видит понятное сообщение, кредиты возвращаются.
- `/remix` сообщает, что ремикс не поддерживается, и не списывает кредиты.

