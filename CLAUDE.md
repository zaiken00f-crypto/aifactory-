# ClipForge — project rules for Claude Code sessions

Personal cloud service that turns long videos into short vertical clips.
Read `docs/ARCHITECTURE.md` for design and `docs/RESEARCH.md` for reference-project findings
before making structural decisions. Do not re-research what is already recorded there.

## Status

- Phase 0 (research): done — `docs/RESEARCH.md`
- Phase 1 (architecture): drafted — `docs/ARCHITECTURE.md`, awaiting the owner's answers (section 14)
- Phase 2 (MVP): not started. No application code exists yet.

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

## Layout (planned)

```
apps/web/         Next.js App Router, TS strict, Tailwind, shadcn/ui, TanStack Query
apps/api/         FastAPI: REST, auth, orchestration, SSE
workers/media/    Dramatiq actors, one module per pipeline step
packages/core/    Pure Python domain logic: schemas, EDL, alignment, LLM adapter, pricing
packages/shared/  Generated TS types from OpenAPI — never edit by hand
prompts/          Versioned prompts: <task>/<version>.md
evals/            Prompt eval set
config/           models.yaml, pricing.yaml, budgets.yaml, platforms.yaml, caption_presets/
infra/            docker-compose, Dockerfiles, Caddyfile
reference/        Shallow clones of reference repos — gitignored, read-only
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

None yet. When Phase 2 scaffolding lands, document here: install, dev, lint, typecheck, test,
type generation, migrations, and how to run a single test.

## Content rights

YouTube download is only for the owner's own content or content they have rights to. The UI must
show this warning when a link is pasted.
