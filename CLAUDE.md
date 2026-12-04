# ClipForge — project rules for Claude Code sessions

Personal cloud service that turns long videos into short vertical clips.
Read `docs/ARCHITECTURE.md` for design and `docs/RESEARCH.md` for reference-project findings
before making structural decisions. Do not re-research what is already recorded there.

## Status

- Phase 0 (research): done — `docs/RESEARCH.md`
- Phase 1 (architecture): done — `docs/ARCHITECTURE.md` (section 15 lists what changed since)
- Phase 2 (MVP): built, awaiting the owner's review. Link → transcript → candidates → clip →
  9:16 render with captions → download, with pipeline view and cost accounting.
  Verified end to end only with fake providers, including the Docker Compose stack (CI job
  `docker` runs `scripts/smoke_compose.sh`). Real STT/LLM calls and YouTube/Drive ingest have
  not been run yet (no API keys in the build sandbox). Not deployed anywhere yet.
- Phase 3 (clip editor): built, awaiting the owner's review. Word-based editing (cut, restore,
  extend, fix caption spelling), render-free preview, caption presets, hook/CTA text, manual
  framing, revision history with restore, batch "clips from accepted" and "render all".
  Same verification caveat as Phase 2.
- Phase 4 (connectors): not started.

Update this section at the end of every phase.

## Working agreement

- Talk to the owner in Russian. Code, comments, commit messages and this file are in English.
  `docs/*.md` are in Russian.
- Work in phases; stop at the end of each phase, show results, wait for approval.
- Small commits with clear messages.
- Never ask for API keys in chat; add placeholders to `.env.example`.
- Verify model names, prices and API details against current docs — do not write them from memory.
  Record verified prices in `config/pricing.yaml` with a `verified_at` date.
- Read files selectively; use grep/glob; tail long logs.

## Layout

```
apps/web/           Next.js App Router, TS strict, Tailwind 4, TanStack Query (design: docs/DESIGN.md)
apps/api/           FastAPI: REST, auth, SSE, media
workers/media/      Dramatiq actors; one handler per pipeline step in steps/
packages/core/      Pure Python domain logic: transcript, selection, EDL, captions, framing,
                    ffmpeg command builder, LLM/STT adapters, pricing. No I/O besides provider calls.
packages/platform/  Shared by API and workers: settings, DB models, migrations, queue,
                    pipeline state machine, cost accounting, storage
packages/shared/    Generated TS types from OpenAPI — never edit src/api.d.ts by hand
prompts/            Versioned prompts: <task>/<version>.md
config/             models.yaml, pricing.yaml, budgets.yaml, platforms.yaml
infra/              docker-compose, Dockerfiles, Caddyfile (docs/DEPLOY.md)
reference/          Shallow clones of reference repos — gitignored, read-only
```

## Non-negotiable design rules

1. **Cheap by default.** Local signals → cheapest text LLM → expensive/multimodal only for the
   shortlist. Never send a whole long video to a model.
2. **Models are config, not code.** Every model call goes through the adapter in
   `packages/core/llm` with a task name; provider/model come from `config/models.yaml`.
3. **Every model call is recorded** in `model_calls` (task, model, tokens, seconds, cost).
   Budgets are checked before the call.
4. **Steps are idempotent and individually restartable.** State lives in Postgres
   (`pipeline_steps`); the queue only delivers work. Cache key includes the source content hash.
5. **Non-destructive editing.** A clip is an EDL JSON document (`clip_revisions`). Analysis writes
   data into the EDL; render only executes it. Never bake an edit into a new intermediate file.
6. **LLMs never produce timestamps.** They reference transcript line IDs or return text; code
   computes boundaries from word timings.
7. **UI never waits on heavy work.** Everything heavy is queued; progress arrives via SSE.
8. No god-files. Pure logic goes to `packages/core` with tests.

## Licensing rules for borrowed code

- MIT/Apache code may be adapted with a header comment `Adapted from <repo> (<license>), <path>`
  and an entry in `THIRD_PARTY_NOTICES.md`.
- Ideas only, no code: supoclip (noncommercial), ClippedAI (CC BY-NC), videoclipper (no license),
  any AGPL/GPL project, and `openshorts/cloud/`.
- Do not use InsightFace pretrained models (non-commercial).

## Commands

```
uv sync && pnpm install && scripts/fetch_models.sh     # install
uv run ruff check . && uv run ruff format --check .    # Python lint
uv run mypy packages apps workers                      # Python types (strict)
uv run pytest                                          # all Python tests (needs ffmpeg)
uv run pytest packages/core/tests/test_core.py -k framing   # a single test
pnpm lint && pnpm typecheck && pnpm build              # web
pnpm gen:api                                           # regenerate TS types after any API change
uv run alembic -c packages/platform/alembic.ini revision --autogenerate -m "..."   # new migration
uv run alembic -c packages/platform/alembic.ini upgrade head
```

Running the stack locally and in Docker: `docs/DEPLOY.md`. Tests use SQLite and the `fake`
provider (see `conftest.py`); the same trick works for manual runs without API keys.

Gotchas:
- `GOOGLE_DRIVE_API_KEY` is deliberately not named `GOOGLE_API_KEY`: the Gemini SDK would pick
  that one up as its own key.
- The queue never retries (`max_retries=0`): a retry could repeat a paid model call. Retries are
  explicit, through `pipeline.retry_step`.
- Step handlers register on import of `clipforge_workers.actors`.
- The API serves files the workers write, so both need the same disk. On hosts without shared
  volumes (Railway, Render) run them as one container: `scripts/start_single.sh`.
- Pass `--env-file .env` to `docker compose`: the compose file lives in `infra/`, the env file
  at the repository root.
- Editing rules live only in Python (`packages/core/edl/edit.py`, `preview.py`). The browser
  executes `ClipOut.preview`; do not re-implement cue packing or framing in TypeScript.
- Words around a clip are stored in the EDL as `deleted` context. "Deleted" therefore means
  "not in the clip", whether cut from the middle or lying outside its edges.

## Content rights

YouTube download is only for the owner's own content or content they have rights to. The UI must
show this warning when a link is pasted.
