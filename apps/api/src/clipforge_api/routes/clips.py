"""Clips and renders."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from clipforge_api.deps import Auth, Db
from clipforge_api.schemas import ClipOut, clip_out
from clipforge_core.edl.edit import ClipEdit, EditError, apply_edit
from clipforge_core.edl.schema import Edl, edl_hash
from clipforge_platform import pipeline
from clipforge_platform.models import Candidate, Clip, ClipRevision, PipelineStep, Render, new_id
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


def _add_revision(session: Db, clip: Clip, edl: Edl) -> None:
    """Append a revision unless the document is identical to the current one."""
    digest = edl_hash(edl)
    latest = clip.revisions[-1]
    if latest.edl_hash == digest:
        return
    session.add(
        ClipRevision(
            id=new_id(), clip_id=clip.id, number=latest.number + 1, edl=edl.model_dump(), edl_hash=digest
        )
    )
    session.commit()
    session.expire(clip)


@router.put("/clips/{clip_id}/edit")
def edit_clip(clip_id: str, body: ClipEdit, session: Db) -> ClipOut:
    """Save the editor state as a new revision. Cheap and synchronous: no media work happens here."""
    clip = _get(session, clip_id)
    if not clip.revisions:
        raise HTTPException(status.HTTP_409_CONFLICT, "the clip is still being prepared")
    try:
        edl = apply_edit(Edl.model_validate(clip.revisions[-1].edl), body)
    except EditError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    _add_revision(session, clip, edl)
    return _out(session, _get(session, clip_id))


@router.post("/clips/{clip_id}/revisions/{number}/restore")
def restore_revision(clip_id: str, number: int, session: Db) -> ClipOut:
    """Make an earlier revision current again by copying it to the top of the history."""
    clip = _get(session, clip_id)
    revision = next((r for r in clip.revisions if r.number == number), None)
    if revision is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "revision not found")
    _add_revision(session, clip, Edl.model_validate(revision.edl))
    return _out(session, _get(session, clip_id))


def _queue_render(session: Db, clip: Clip, *, skip_done: bool) -> pipeline.Dispatch:
    """Queue a render of the current revision unless one is in flight (or, optionally, done)."""
    revision = clip.revisions[-1]
    reusable = ("queued", "running", "done") if skip_done else ("queued", "running")
    if any(r.edl_hash == revision.edl_hash and r.status in reusable for r in clip.renders):
        return []
    render = Render(id=new_id(), clip_id=clip.id, revision_id=revision.id, edl_hash=revision.edl_hash)
    session.add(render)
    session.flush()
    return pipeline.create_render_step(session, clip, render)


@router.post("/clips/{clip_id}/render", status_code=status.HTTP_202_ACCEPTED)
def render_clip(clip_id: str, session: Db) -> ClipOut:
    """Queue a render of the current revision. A render already in flight is reused."""
    clip = _get(session, clip_id)
    if not clip.revisions:
        raise HTTPException(status.HTTP_409_CONFLICT, "the clip is still being prepared")
    ready = _queue_render(session, clip, skip_done=False)
    session.commit()
    dispatch(ready)
    session.expire_all()
    return _out(session, _get(session, clip_id))


@router.post("/videos/{video_id}/renders", status_code=status.HTTP_202_ACCEPTED)
def render_all(video_id: str, session: Db) -> list[ClipOut]:
    """Render every clip of the video whose current revision has no render yet."""
    clips = session.scalars(select(Clip).where(Clip.video_id == video_id).options(*_LOAD)).all()
    ready: pipeline.Dispatch = []
    for clip in clips:
        if clip.revisions:
            ready += _queue_render(session, clip, skip_done=True)
    session.commit()
    dispatch(ready)
    session.expire_all()
    return list_clips(session, video_id)


@router.delete("/clips/{clip_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_clip(clip_id: str, session: Db) -> None:
    clip = _get(session, clip_id)
    candidate = session.get(Candidate, clip.candidate_id) if clip.candidate_id else None
    if candidate is not None:
        candidate.status = "new"
    session.delete(clip)
