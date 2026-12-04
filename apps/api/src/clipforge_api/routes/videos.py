"""Videos, pipeline steps and candidates."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from clipforge_api.deps import Auth, Cfg, Db
from clipforge_api.schemas import (
    CandidateOut,
    CandidatePatch,
    ClipOut,
    VideoCreate,
    VideoOut,
    VideoPatch,
    clip_out,
    video_out,
)
from clipforge_platform import events, pipeline
from clipforge_platform.accounting import get_config
from clipforge_platform.models import Candidate, Clip, PipelineStep, Video, new_id
from clipforge_platform.queue import dispatch
from clipforge_platform.sources import SourceError, classify_source
from clipforge_platform.storage import get_storage, video_dir

router = APIRouter(prefix="/api/v1", dependencies=[Auth], tags=["videos"])

_LOAD = (
    selectinload(Video.steps),
    selectinload(Video.assets),
    selectinload(Video.candidates),
    selectinload(Video.clips),
)


def _get_video(session: Db, video_id: str) -> Video:
    video = session.scalar(select(Video).where(Video.id == video_id).options(*_LOAD))
    if video is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "video not found")
    return video


def _out(video: Video) -> VideoOut:
    return video_out(video, default_budget=get_config().budgets.per_video, order=pipeline.VIDEO_STEPS)


@router.get("/videos")
def list_videos(session: Db) -> list[VideoOut]:
    rows = session.scalars(select(Video).options(*_LOAD).order_by(Video.created_at.desc())).all()
    return [_out(v) for v in rows]


@router.post("/videos", status_code=status.HTTP_201_CREATED)
def create_video(body: VideoCreate, session: Db, settings: Cfg) -> VideoOut:
    if not body.rights_confirmed:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "confirm that this is your own content or that you hold the rights to it",
        )
    try:
        source = classify_source(body.url, allow_local=settings.allow_local_sources)
    except SourceError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    video = Video(id=new_id(), source_kind=source.kind, source_url=source.url, title=body.title.strip())
    session.add(video)
    session.flush()
    ready = pipeline.create_video_pipeline(session, video)
    session.commit()
    dispatch(ready)
    events.publish("video", video_id=video.id, status="created")
    return _out(_get_video(session, video.id))


@router.get("/videos/{video_id}")
def get_video(video_id: str, session: Db) -> VideoOut:
    return _out(_get_video(session, video_id))


@router.patch("/videos/{video_id}")
def patch_video(video_id: str, body: VideoPatch, session: Db) -> VideoOut:
    video = _get_video(session, video_id)
    if body.title is not None:
        video.title = body.title.strip()
    if body.budget_usd is not None:
        video.budget_usd = body.budget_usd
    return _out(video)


@router.delete("/videos/{video_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_video(video_id: str, session: Db) -> None:
    video = _get_video(session, video_id)
    session.delete(video)
    session.commit()
    get_storage().delete(video_dir(video_id))
    events.publish("video", video_id=video_id, status="deleted")


@router.post("/videos/{video_id}/steps/{step_id}/retry")
def retry_step(video_id: str, step_id: str, session: Db) -> VideoOut:
    step = session.get(PipelineStep, step_id)
    if step is None or step.video_id != video_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "step not found")
    ready = pipeline.retry_step(session, step)
    session.commit()
    dispatch(ready)
    events.publish("step", video_id=video_id, step_id=step.id, step=step.step, status=step.status)
    return _out(_get_video(session, video_id))


@router.get("/videos/{video_id}/candidates")
def list_candidates(video_id: str, session: Db) -> list[CandidateOut]:
    _get_video(session, video_id)
    clip_by_candidate = {
        c.candidate_id: c.id for c in session.scalars(select(Clip).where(Clip.video_id == video_id))
    }
    rows = session.scalars(
        select(Candidate)
        .where(Candidate.video_id == video_id)
        .order_by(Candidate.score.desc().nulls_last(), Candidate.first_pass_score.desc())
    ).all()
    return [CandidateOut.of(row, clip_by_candidate.get(row.id)) for row in rows]


@router.patch("/candidates/{candidate_id}")
def patch_candidate(candidate_id: str, body: CandidatePatch, session: Db) -> CandidateOut:
    row = session.get(Candidate, candidate_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")
    row.status = body.status
    clip = session.scalar(select(Clip).where(Clip.candidate_id == row.id))
    return CandidateOut.of(row, clip.id if clip else None)


def _clip_out(session: Db, clip: Clip, candidate: Candidate) -> ClipOut:
    steps = session.scalars(select(PipelineStep).where(PipelineStep.clip_id == clip.id)).all()
    return clip_out(clip, candidate, list(steps))


def _start_clip(session: Db, candidate: Candidate) -> tuple[Clip, pipeline.Dispatch]:
    candidate.status = "accepted"
    clip = Clip(id=new_id(), video_id=candidate.video_id, candidate_id=candidate.id, title=candidate.title)
    session.add(clip)
    session.flush()
    return clip, pipeline.create_edit_step(session, clip)


@router.post("/candidates/{candidate_id}/clip", status_code=status.HTTP_201_CREATED)
def create_clip(candidate_id: str, session: Db) -> ClipOut:
    """Accept a candidate: create its clip and queue the automatic edit. Idempotent."""
    candidate = session.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found")
    existing = session.scalar(select(Clip).where(Clip.candidate_id == candidate_id))
    if existing is not None:
        return _clip_out(session, existing, candidate)
    clip, ready = _start_clip(session, candidate)
    session.commit()
    dispatch(ready)
    session.refresh(clip)
    return _clip_out(session, clip, candidate)


@router.post("/videos/{video_id}/clips", status_code=status.HTTP_201_CREATED)
def create_clips_for_accepted(video_id: str, session: Db) -> list[ClipOut]:
    """Create a clip for every accepted candidate that does not have one yet."""
    _get_video(session, video_id)
    taken = select(Clip.candidate_id).where(Clip.video_id == video_id, Clip.candidate_id.is_not(None))
    candidates = session.scalars(
        select(Candidate).where(
            Candidate.video_id == video_id, Candidate.status == "accepted", Candidate.id.not_in(taken)
        )
    ).all()
    started = [(candidate, *_start_clip(session, candidate)) for candidate in candidates]
    session.commit()
    for _, _, ready in started:
        dispatch(ready)
    events.publish("video", video_id=video_id, status="clips")
    out = []
    for candidate, clip, _ in started:
        session.refresh(clip)
        out.append(_clip_out(session, clip, candidate))
    return out
