#!/usr/bin/env bash
# Run migrations, the workers and the API in one container.
# For hosts where services cannot share a disk (Railway, Render): the API serves the files
# the workers write, so both must see the same volume.
set -euo pipefail

alembic -c packages/platform/alembic.ini upgrade head

dramatiq clipforge_workers.actors -Q io cpu llm render -p "${WORKER_PROCESSES:-2}" -t 2 &
worker=$!
uvicorn clipforge_api.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips '*' &
api=$!

trap 'kill -TERM "$worker" "$api" 2>/dev/null || true' TERM INT
# Stop the container when either process dies, so the platform restarts it.
wait -n "$worker" "$api"
status=$?
kill -TERM "$worker" "$api" 2>/dev/null || true
wait || true
exit "$status"
