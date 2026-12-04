# Запуск и развёртывание

## На сервере (Docker Compose)

Нужен сервер с Docker: от 4 vCPU и 8 ГБ памяти, диск от 80 ГБ (исходники хранятся 7 дней).

```bash
cp .env.example .env
```

Заполните `.env`: `ADMIN_PASSWORD`, `SESSION_SECRET`, `POSTGRES_PASSWORD`, ключи провайдеров,
`SITE_ADDRESS` (домен — тогда Caddy сам получит сертификат).

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d --build
```

Миграции применяются автоматически сервисом `migrate`. Интерфейс — на `SITE_ADDRESS`.

### Ключи

| Переменная | Зачем | Обязательна |
|---|---|---|
| `ELEVENLABS_API_KEY` | транскрипт (Scribe) | да, либо `SONIOX_API_KEY` и `provider: soniox` в `config/models.yaml` |
| `GEMINI_API_KEY` | поиск моментов | да |
| `ANTHROPIC_API_KEY` | оценка шорт-листа | да |
| `GOOGLE_DRIVE_API_KEY` | ссылки Google Drive | только для Drive |

### YouTube с сервера

YouTube может блокировать IP дата-центров. Если шаг «Загрузка» падает с ошибкой бота:

1. задайте `YTDLP_PROXY` (резидентный прокси), и/или
2. включите PO-токены: `INSTALL_POT_PLUGIN=1`, `YTDLP_POT_BASE_URL=http://pot-provider:4416`,
   запуск с `--profile youtube-pot`;
3. запасной путь — положить файл на Google Drive и вставить ссылку на него.

## На Railway (или другом хостинге без общего диска)

Vercel для сервиса целиком не подходит: там нет долгих фоновых задач, ffmpeg и постоянного диска.
На Railway сервисы не могут делить один диск, а API отдаёт файлы, которые пишут воркеры, — поэтому
API и воркеры запускаются одним контейнером.

| Сервис | Из чего | Настройки |
|---|---|---|
| Postgres | шаблон Railway | — |
| Redis | шаблон Railway | — |
| `app` | `infra/Dockerfile.python` | команда запуска `scripts/start_single.sh`; диск (volume) на `/data`; переменные из `.env.example`, `DATABASE_URL` из Postgres, `REDIS_URL` из Redis |
| `web` | `infra/Dockerfile.web` | аргумент сборки `API_URL` — внутренний адрес сервиса `app` (например `http://app.railway.internal:8000`); публичный домен |

Публичный домен нужен только сервису `web`: он сам проксирует `/api` в `app`. Для `app` задайте
`PORT=8000`, `COOKIE_SECURE=true`, `ADMIN_PASSWORD` и `SESSION_SECRET`.

## Локально без Docker

Нужны Python 3.13 + uv, Node 22 + pnpm, ffmpeg, PostgreSQL, Redis.

```bash
uv sync && pnpm install && scripts/fetch_models.sh
```

```bash
set -a; source .env; set +a
```

```bash
uv run alembic -c packages/platform/alembic.ini upgrade head
```

```bash
uv run uvicorn clipforge_api.main:app --port 8000
```

```bash
uv run dramatiq clipforge_workers.actors -Q io cpu llm render -p 2 -t 2
```

```bash
pnpm dev:web
```

Без ключей можно проверить весь путь на подставных моделях: в копии `config/` укажите
`provider: fake` для задач `transcribe`, `understand`, `rank` и задайте `CONFIG_DIR`.
