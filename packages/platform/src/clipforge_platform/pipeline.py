"""Pipeline state machine. Postgres is the source of truth; the queue only delivers work."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from clipforge_platform.models import Clip, PipelineStep, Render, Video, new_id

VIDEO_STEPS: tuple[str, ...] = ("ingest", "proxy", "transcribe", "signals", "understand", "rank")

DEPENDS_ON: dict[str, tuple[str, ...]] = {
    "ingest": (),
    "proxy": ("ingest",),
    "transcribe": ("proxy",),
    "signals": ("proxy",),
    "understand": ("transcribe", "signals"),
    "rank": ("understand",),
}

Dispatch = list[tuple[str, str]]


def _video_steps(session: Session, video_id: str) -> dict[str, PipelineStep]:
    rows = session.scalars(
        select(PipelineStep).where(PipelineStep.video_id == video_id, PipelineStep.clip_id.is_(None))
    )
    return {row.step: row for row in rows}


def create_video_pipeline(session: Session, video: Video) -> Dispatch:
    for name in VIDEO_STEPS:
        session.add(PipelineStep(id=new_id(), video_id=video.id, step=name))
    session.flush()
    return advance(session, video.id)


def advance(session: Session, video_id: str) -> Dispatch:
    """Queue every pending video-level step whose dependencies are done."""
    steps = _video_steps(session, video_id)
    ready: Dispatch = []
    for name in VIDEO_STEPS:
        step = steps.get(name)
        if step is None or step.status != "pending":
            continue
        if all(steps[dep].status == "done" for dep in DEPENDS_ON[name] if dep in steps):
            step.status = "queued"
            ready.append((step.id, step.step))
    return ready


def _downstream(name: str) -> set[str]:
    out: set[str] = set()
    frontier = [name]
    while frontier:
        current = frontier.pop()
        for step, deps in DEPENDS_ON.items():
            if current in deps and step not in out:
                out.add(step)
                frontier.append(step)
    return out


def _reset(step: PipelineStep) -> None:
    step.status = "pending"
    step.progress = 0.0
    step.message = ""
    step.error = None
    step.cached = False
    step.cost_usd = 0.0
    step.artifact_id = None
    step.started_at = None
    step.finished_at = None


def retry_step(session: Session, step: PipelineStep) -> Dispatch:
    """Re-run one step and everything that depends on it."""
    if step.clip_id is not None:
        _reset(step)
        step.status = "queued"
        return [(step.id, step.step)]
    steps = _video_steps(session, step.video_id)
    for name in {step.step, *_downstream(step.step)}:
        if name in steps:
            _reset(steps[name])
    session.flush()
    return advance(session, step.video_id)


def create_edit_step(session: Session, clip: Clip) -> Dispatch:
    step = PipelineStep(id=new_id(), video_id=clip.video_id, clip_id=clip.id, step="edit", status="queued")
    session.add(step)
    return [(step.id, step.step)]


def create_render_step(session: Session, clip: Clip, render: Render) -> Dispatch:
    step = PipelineStep(
        id=new_id(),
        video_id=clip.video_id,
        clip_id=clip.id,
        render_id=render.id,
        step="render",
        status="queued",
    )
    session.add(step)
    return [(step.id, step.step)]
