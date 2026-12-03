"""Auth, costs, configuration, queue status, live events and media files."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sse_starlette.sse import EventSourceResponse

from clipforge_api.deps import (
    COOKIE,
    Auth,
    Cfg,
    Db,
    is_authenticated,
    issue_session,
    password_matches,
)
from clipforge_api.schemas import (
    CallOut,
    ConfigOut,
    CostBucket,
    CostsOut,
    LoginIn,
    MeOut,
    TaskModelOut,
)
from clipforge_core.captions.presets import BUILTIN
from clipforge_platform.accounting import get_config
from clipforge_platform.events import CHANNEL
from clipforge_platform.models import ModelCall, PipelineStep, Video
from clipforge_platform.storage import get_storage

public = APIRouter(prefix="/api/v1", tags=["system"])
router = APIRouter(prefix="/api/v1", dependencies=[Auth], tags=["system"])

_attempts: dict[str, list[float]] = defaultdict(list)
_MAX_ATTEMPTS, _WINDOW = 8, 300.0


@public.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@public.get("/auth/me")
def me(settings: Cfg, cf_session: Annotated[str | None, Cookie()] = None) -> MeOut:
    return MeOut(
        authenticated=is_authenticated(settings, cf_session),
        auth_enabled=bool(settings.admin_password),
    )


@public.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, settings: Cfg) -> MeOut:
    client = request.client.host if request.client else "unknown"
    current = time.monotonic()
    recent = [t for t in _attempts[client] if current - t < _WINDOW]
    if len(recent) >= _MAX_ATTEMPTS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts; try again later")
    if not password_matches(settings, body.password):
        _attempts[client] = [*recent, current]
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong password")
    _attempts.pop(client, None)
    response.set_cookie(
        COOKIE,
        issue_session(settings),
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return MeOut(authenticated=True, auth_enabled=True)


@public.post("/auth/logout")
def logout(response: Response) -> MeOut:
    response.delete_cookie(COOKIE, path="/")
    return MeOut(authenticated=False, auth_enabled=True)


@router.get("/costs")
def costs(session: Db) -> CostsOut:
    def buckets(column: object, labels: dict[str, str] | None = None) -> list[CostBucket]:
        rows = session.execute(
            select(column, func.sum(ModelCall.cost_usd), func.count())  # type: ignore[call-overload]
            .group_by(column)
            .order_by(func.sum(ModelCall.cost_usd).desc())
        ).all()
        return [
            CostBucket(
                key=str(key or ""),
                label=(labels or {}).get(str(key), str(key or "—")),
                cost_usd=round(float(cost or 0), 6),
                calls=int(calls),
            )
            for key, cost, calls in rows
        ]

    titles = {v.id: v.title or v.source_url for v in session.scalars(select(Video))}
    total = session.scalar(select(func.coalesce(func.sum(ModelCall.cost_usd), 0.0)))
    recent = session.scalars(select(ModelCall).order_by(ModelCall.created_at.desc()).limit(100)).all()
    return CostsOut(
        total_usd=round(float(total or 0), 6),
        by_video=buckets(ModelCall.video_id, titles),
        by_model=buckets(ModelCall.model),
        by_step=buckets(ModelCall.step),
        recent=[
            CallOut(
                id=c.id,
                video_id=c.video_id,
                step=c.step,
                task=c.task,
                provider=c.provider,
                model=c.model,
                input_tokens=c.input_tokens,
                output_tokens=c.output_tokens,
                cache_read_tokens=c.cache_read_tokens,
                audio_seconds=c.audio_seconds,
                cost_usd=c.cost_usd,
                duration_ms=c.duration_ms,
                ok=c.ok,
                error=c.error,
                created_at=c.created_at,
            )
            for c in recent
        ],
    )


@router.get("/config")
def config(settings: Cfg) -> ConfigOut:
    cfg = get_config()
    return ConfigOut(
        models=[
            TaskModelOut(task=name, provider=task.provider, model=task.model)
            for name, task in cfg.models.tasks.items()
        ],
        pricing_verified_at=cfg.pricing.verified_at,
        clip_min_seconds=cfg.platforms.clip.min_seconds,
        clip_max_seconds=cfg.platforms.clip.max_seconds,
        budget_per_video=cfg.budgets.per_video,
        source_retention_days=settings.source_retention_days,
        weights=cfg.platforms.weights,
        caption_presets=list(BUILTIN.values()),
    )


@router.get("/queues")
def queues(session: Db) -> dict[str, dict[str, int]]:
    """Counts of steps by name and status: the queue status page."""
    out: dict[str, dict[str, int]] = defaultdict(dict)
    rows = session.execute(
        select(PipelineStep.step, PipelineStep.status, func.count()).group_by(
            PipelineStep.step, PipelineStep.status
        )
    ).all()
    for step, state, count in rows:
        out[step][state] = int(count)
    return out


@router.get("/events")
async def stream_events(request: Request, settings: Cfg) -> EventSourceResponse:
    """Server-sent events relayed from Redis. Clients refetch state on (re)connect."""

    async def generator() -> AsyncIterator[dict[str, str]]:
        client = aioredis.Redis.from_url(settings.redis_url)
        pubsub = client.pubsub()
        await pubsub.subscribe(CHANNEL)
        try:
            yield {"event": "ready", "data": "{}"}
            while not await request.is_disconnected():
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=5.0)
                if message is not None:
                    yield {"event": "message", "data": message["data"].decode()}
                else:
                    await asyncio.sleep(0)
        finally:
            await pubsub.unsubscribe(CHANNEL)
            await pubsub.aclose()
            await client.aclose()

    return EventSourceResponse(generator(), ping=15)


_MEDIA_TYPES = {
    ".m3u8": "application/vnd.apple.mpegurl",
    ".ts": "video/mp2t",
    ".mp4": "video/mp4",
    ".jpg": "image/jpeg",
    ".mp3": "audio/mpeg",
}


@router.get("/media/{path:path}")
def media(path: str, download: str | None = None) -> FileResponse:
    """Serve a stored file. Range requests are handled by Starlette."""
    storage = get_storage()
    try:
        target = storage.path(path)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found") from exc
    if not target.is_file() or target.suffix not in _MEDIA_TYPES or target.name.startswith("source"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    immutable = target.suffix in {".ts", ".jpg"}
    headers = {"Cache-Control": "private, max-age=31536000, immutable" if immutable else "private, no-cache"}
    return FileResponse(
        target,
        media_type=_MEDIA_TYPES[target.suffix],
        headers=headers,
        filename=download if download else None,
    )
