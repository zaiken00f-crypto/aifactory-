"""Clips and renders."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from clipforge_api.deps import Auth, Db
from clipforge_api.schemas import ClipOut, clip_out
from clipforge_platform import pipeline
from clipforge_platform.models import Candidate, Clip, PipelineStep, Render, new_id
from clipforge_platform.queue import dispatch

router = APIRouter(prefix="/api/v1", dependencies=[Auth], tags=["clips"])

_LOAD = (selectinload(Clip.revisions), selectinload(Clip.renders), selectinload(Clip.video))


def _out(session: Db, clip: Clip) -> ClipOut:
    candidate = session.get(Candidate, clip.candidate_id) if clip.candidate_id else None
    steps = session.scalars(
        select(PipelineStep).where(PipelineStep.clip_id == clip.id).order_by(PipelineStep.created_at)
    ).all()
    return clip_out(clip, candidate, list(steps))


def _get(session: Db, clip_id: str) -> Clip:
    clip = session.scalar(select(Clip).where(Clip.id == clip_id).options(*_LOAD))
    if clip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "clip not found")
    return clip


@router.get("/clips")
def list_clips(session: Db, video_id: str | None = None) -> list[ClipOut]:
    query = select(Clip).options(*_LOAD).order_by(Clip.created_at.desc())
    if video_id:
        query = query.where(Clip.video_id == video_id)
    return [_out(session, clip) for clip in session.scalars(query).all()]


@router.get("/clips/{clip_id}")
def get_clip(clip_id: str, session: Db) -> ClipOut:
    return _out(session, _get(session, clip_id))


@router.post("/clips/{clip_id}/render", status_code=status.HTTP_202_ACCEPTED)
def render_clip(clip_id: str, session: Db) -> ClipOut:
    """Queue a render of the current revision. A render already in flight is reused."""
    clip = _get(session, clip_id)
    if not clip.revisions:
        raise HTTPException(status.HTTP_409_CONFLICT, "the clip is still being prepared")
    revision = clip.revisions[-1]
    active = next(
        (r for r in clip.renders if r.edl_hash == revision.edl_hash and r.status in ("queued", "running")),
        None,
    )
    if active is None:
        render = Render(id=new_id(), clip_id=clip.id, revision_id=revision.id, edl_hash=revision.edl_hash)
        session.add(render)
        session.flush()
        ready = pipeline.create_render_step(session, clip, render)
        session.commit()
        dispatch(ready)
        session.refresh(clip)
    return _out(session, _get(session, clip_id))


@router.delete("/clips/{clip_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_clip(clip_id: str, session: Db) -> None:
    clip = _get(session, clip_id)
    candidate = session.get(Candidate, clip.candidate_id) if clip.candidate_id else None
    if candidate is not None:
        candidate.status = "new"
    session.delete(clip)
