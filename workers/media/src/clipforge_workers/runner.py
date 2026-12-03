"""Step execution: status transitions, progress, artifact cache, error capture."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import structlog
from sqlalchemy import select

from clipforge_core.llm.router import ModelRouter
from clipforge_platform import events, pipeline
from clipforge_platform.accounting import make_router
from clipforge_platform.db import session_scope
from clipforge_platform.models import Artifact, PipelineStep, Video, new_id, now
from clipforge_platform.queue import dispatch
from clipforge_platform.settings import Settings, get_settings
from clipforge_platform.storage import Storage, get_storage

log = structlog.get_logger()


class StepFailed(RuntimeError):
    """An expected, user-facing failure. The message is shown in the UI as is."""


@dataclass
class StepContext:
    step_id: str
    video_id: str
    step: str
    clip_id: str | None = None
    render_id: str | None = None
    settings: Settings = field(default_factory=get_settings)
    storage: Storage = field(default_factory=get_storage)
    _last_progress: float = 0.0

    def progress(self, fraction: float, message: str = "") -> None:
        """Persist and broadcast progress, at most a few times per second."""
        current = time.monotonic()
        if fraction < 1.0 and current - self._last_progress < 0.4:
            return
        self._last_progress = current
        fraction = max(0.0, min(1.0, fraction))
        with session_scope() as session:
            row = session.get(PipelineStep, self.step_id)
            if row is not None:
                row.progress = fraction
                if message:
                    row.message = message
        events.publish(
            "step",
            video_id=self.video_id,
            clip_id=self.clip_id,
            step_id=self.step_id,
            step=self.step,
            status="running",
            progress=round(fraction, 3),
            message=message,
        )

    def router(self) -> ModelRouter:
        return make_router(self.video_id, self.step_id, self.step)

    def source_key(self) -> str:
        with session_scope() as session:
            video = session.get(Video, self.video_id)
            if video is None or not video.source_key:
                raise StepFailed("video has no source identity yet; re-run ingest")
            return video.source_key

    # --- artifacts -------------------------------------------------------------

    def artifact_of(self, step: str) -> tuple[str, dict[str, Any]]:
        """(artifact id, payload) produced by an earlier video-level step."""
        with session_scope() as session:
            row = session.scalar(
                select(PipelineStep).where(
                    PipelineStep.video_id == self.video_id,
                    PipelineStep.clip_id.is_(None),
                    PipelineStep.step == step,
                )
            )
            artifact = session.get(Artifact, row.artifact_id) if row and row.artifact_id else None
            if artifact is None:
                raise StepFailed(f"step '{step}' has not produced a result yet")
            return artifact.id, artifact.payload

    def cached_or_compute(
        self, inputs: dict[str, Any], compute: Callable[[], dict[str, Any]]
    ) -> dict[str, Any]:
        """Return the cached payload for these inputs or compute and store it.

        The cache key is (source identity, step, hash of inputs), so re-ingesting the same
        video or retrying a step with unchanged inputs costs nothing.
        """
        source_key = self.source_key()
        input_hash = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()
        with session_scope() as session:
            hit = session.scalar(
                select(Artifact).where(
                    Artifact.source_key == source_key,
                    Artifact.step == self.step,
                    Artifact.input_hash == input_hash,
                )
            )
            if hit is not None:
                row = session.get(PipelineStep, self.step_id)
                if row is not None:
                    row.artifact_id = hit.id
                    row.cached = True
                return hit.payload
        payload = compute()
        with session_scope() as session:
            artifact = Artifact(
                id=new_id(),
                source_key=source_key,
                step=self.step,
                input_hash=input_hash,
                payload=payload,
            )
            session.add(artifact)
            row = session.get(PipelineStep, self.step_id)
            if row is not None:
                row.artifact_id = artifact.id
        return payload


Handler = Callable[[StepContext], None]
_HANDLERS: dict[str, Handler] = {}


def handler(step: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        _HANDLERS[step] = fn
        return fn

    return register


def run_step(step_id: str) -> None:
    """Execute one step. Safe to call twice: only a queued step is picked up."""
    with session_scope() as session:
        row = session.get(PipelineStep, step_id)
        if row is None or row.status != "queued":
            return
        row.status = "running"
        row.progress = 0.0
        row.error = None
        row.attempt += 1
        row.started_at = now()
        ctx = StepContext(
            step_id=row.id,
            video_id=row.video_id,
            step=row.step,
            clip_id=row.clip_id,
            render_id=row.render_id,
        )
    bound = log.bind(step_id=step_id, video_id=ctx.video_id, step=ctx.step)
    bound.info("step.start")
    _emit(ctx, "running")

    error: str | None = None
    try:
        fn = _HANDLERS.get(ctx.step)
        if fn is None:
            raise StepFailed(f"no handler for step '{ctx.step}'")
        fn(ctx)
    except StepFailed as exc:
        error = str(exc)
    except Exception as exc:
        bound.exception("step.crash")
        error = f"{type(exc).__name__}: {exc}"[:2000]

    ready: pipeline.Dispatch = []
    with session_scope() as session:
        row = session.get(PipelineStep, step_id)
        if row is None:
            return
        row.finished_at = now()
        if error is None:
            row.status = "done"
            row.progress = 1.0
            if row.clip_id is None:
                session.flush()
                ready = pipeline.advance(session, row.video_id)
        else:
            row.status = "failed"
            row.error = error
    dispatch(ready)
    bound.info("step.end", status="done" if error is None else "failed", error=error)
    _emit(ctx, "done" if error is None else "failed", error=error)
    for queued_id, queued_step in ready:
        events.publish("step", video_id=ctx.video_id, step_id=queued_id, step=queued_step, status="queued")


def _emit(ctx: StepContext, status: str, error: str | None = None) -> None:
    events.publish(
        "step",
        video_id=ctx.video_id,
        clip_id=ctx.clip_id,
        step_id=ctx.step_id,
        step=ctx.step,
        status=status,
        error=error,
    )
