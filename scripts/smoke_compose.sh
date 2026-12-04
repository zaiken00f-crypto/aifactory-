#!/usr/bin/env bash
# End-to-end check of the Docker Compose stack with fake model providers:
# video -> candidates -> clip -> edit -> render. Run from the repository root with the stack up.
set -euo pipefail

base="${1:-http://localhost}"
compose=(docker compose --env-file .env -f infra/docker-compose.yml)
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

echo "waiting for the API"
for _ in $(seq 60); do
  curl -fsS "$base/api/v1/healthz" >/dev/null 2>&1 && break
  sleep 2
done
curl -fsS "$base/api/v1/healthz" >/dev/null
curl -fsS -o /dev/null "$base/login"

"${compose[@]}" exec -T worker ffmpeg -v error -y \
  -f lavfi -i "testsrc2=size=1280x720:rate=30:duration=90" \
  -f lavfi -i "sine=frequency=220:duration=90" \
  -c:v libx264 -preset ultrafast -c:a aac -shortest /data/smoke.mp4

video=$(curl -fsS -X POST "$base/api/v1/videos" -H 'Content-Type: application/json' \
  -d '{"url": "/data/smoke.mp4", "rights_confirmed": true}' | json "d['id']")
echo "video $video"
for _ in $(seq 90); do
  status=$(curl -fsS "$base/api/v1/videos/$video" | json "d['status']")
  [ "$status" = ready ] && break
  [ "$status" = failed ] && { curl -fsS "$base/api/v1/videos/$video" | json "[(s['step'], s['error']) for s in d['steps']]"; exit 1; }
  sleep 2
done
[ "$status" = ready ]

candidate=$(curl -fsS "$base/api/v1/videos/$video/candidates" | json "d[0]['id']")
clip=$(curl -fsS -X POST "$base/api/v1/candidates/$candidate/clip" | json "d['id']")
for _ in $(seq 60); do
  revision=$(curl -fsS "$base/api/v1/clips/$clip" | json "d['revision']")
  [ "$revision" != None ] && break
  sleep 2
done
[ "$revision" != None ]

curl -fsS -X POST "$base/api/v1/clips/$clip/render" >/dev/null
for _ in $(seq 90); do
  render=$(curl -fsS "$base/api/v1/clips/$clip" | json "d['renders'][0]['status']")
  [ "$render" = done ] && break
  [ "$render" = failed ] && exit 1
  sleep 2
done
[ "$render" = done ]
url=$(curl -fsS "$base/api/v1/clips/$clip" | json "d['renders'][0]['url']")
size=$(curl -fsS -o /dev/null -w '%{size_download}' "$base$url")
echo "rendered clip: $size bytes"
[ "$size" -gt 100000 ]
# The stream never ends, so the timeout is the expected way out.
(timeout 5 curl -fsSN "$base/api/v1/events" || true) | head -1 | grep -q "event: ready"
echo "smoke test passed"
