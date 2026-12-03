"""Response and request models. These define the OpenAPI contract the web app is typed from."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clipforge_core.captions.presets import CaptionPreset
from clipforge_core.edl.schema import Edl
from clipforge_core.preview import Preview, build_preview
from clipforge_platform.models import Candidate, Clip, PipelineStep, Render, Video

MEDIA_PREFIX = "/api/v1/media/"


class StepOut(BaseModel):
    id: str
    step: str
    status: str
    progress: float
    message: str
    error: str | None
    cached: bool
    cost_usd: float
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, row: PipelineStep) -> StepOut:
        return cls(
            id=row.id,
            step=row.step,
            status=row.status,
            progress=row.progress,
            message=row.message,
            error=row.error,
            cached=row.cached,
            cost_usd=row.cost_usd,
            started_at=row.started_at,
            finished_at=row.finished_at,
        )


class SpriteOut(BaseModel):
    url: str
    interval: int
    cols: int
    rows: int
    width: int
    height: int


class ChapterOut(BaseModel):
    title: str
    start: float


class VideoOut(BaseModel):
    id: str
    title: str
    source_kind: str
    source_url: str
    duration: float
    width: int
    height: int
    language: str | None
    summary: str
    chapters: list[ChapterOut]
    status: str  # processing | ready | failed
    cost_usd: float
    budget_usd: float
    source_deleted: bool
    candidate_count: int
    clip_count: int
    created_at: datetime
    steps: list[StepOut]
    hls_url: str | None
    sprite: SpriteOut | None


def video_status(steps: list[PipelineStep]) -> str:
    video_level = [s for s in steps if s.clip_id is None]
    if any(s.status == "failed" for s in video_level):
        return "failed"
    if video_level and all(s.status == "done" for s in video_level):
        return "ready"
    return "processing"


def video_out(video: Video, *, default_budget: float, order: tuple[str, ...]) -> VideoOut:
    assets = {a.kind: a for a in video.assets if a.kind != "render"}
    sprite = assets.get("sprite")
    hls = assets.get("hls")
    video_steps = sorted(
        (s for s in video.steps if s.clip_id is None),
        key=lambda s: order.index(s.step) if s.step in order else 99,
    )
    return VideoOut(
        id=video.id,
        title=video.title,
        source_kind=video.source_kind,
        source_url=video.source_url,
        duration=video.duration,
        width=video.width,
        height=video.height,
        language=video.language,
        summary=video.summary,
        chapters=[
            ChapterOut(title=c.get("title", ""), start=float(c.get("start", 0))) for c in video.chapters or []
        ],
        status=video_status(video.steps),
        cost_usd=round(sum(s.cost_usd for s in video.steps), 6),
        budget_usd=video.budget_usd if video.budget_usd is not None else default_budget,
        source_deleted=video.source_deleted,
        candidate_count=len(video.candidates),
        clip_count=len(video.clips),
        created_at=video.created_at,
        steps=[StepOut.of(s) for s in video_steps],
        hls_url=MEDIA_PREFIX + hls.path if hls else None,
        sprite=SpriteOut(
            url=MEDIA_PREFIX + sprite.path,
            **{k: sprite.meta[k] for k in ("interval", "cols", "rows", "width", "height")},
        )
        if sprite
        else None,
    )


class VideoCreate(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    rights_confirmed: bool = False
    title: str = ""


class VideoPatch(BaseModel):
    title: str | None = None
    budget_usd: float | None = Field(default=None, ge=0, le=1000)


class PlatformCopyOut(BaseModel):
    title: str = ""
    description: str = ""
    hashtags: list[str] = Field(default_factory=list)


class CandidateOut(BaseModel):
    id: str
    video_id: str
    start: float
    end: float
    duration: float
    title: str
    reason: str
    text: str
    first_pass_score: int
    score: int | None
    criteria: dict[str, int] | None
    hook_text: str
    why: str
    copy_by_platform: dict[str, PlatformCopyOut]
    status: str
    clip_id: str | None

    @classmethod
    def of(cls, row: Candidate, clip_id: str | None) -> CandidateOut:
        return cls(
            id=row.id,
            video_id=row.video_id,
            start=row.start,
            end=row.end,
            duration=round(row.end - row.start, 2),
            title=row.title,
            reason=row.reason,
            text=row.text,
            first_pass_score=row.first_pass_score,
            score=row.score,
            criteria=row.criteria,
            hook_text=row.hook_text,
            why=row.why,
            copy_by_platform={k: PlatformCopyOut(**v) for k, v in (row.copy or {}).items()},
            status=row.status,
            clip_id=clip_id,
        )


class CandidatePatch(BaseModel):
    status: str = Field(pattern="^(new|accepted|rejected)$")


class RenderOut(BaseModel):
    id: str
    status: str
    url: str | None
    size: int
    duration: float
    render_seconds: float
    stale: bool  # the EDL changed after this render
    created_at: datetime

    @classmethod
    def of(cls, row: Render, current_hash: str | None) -> RenderOut:
        return cls(
            id=row.id,
            status=row.status,
            url=MEDIA_PREFIX + row.path if row.path else None,
            size=row.size,
            duration=row.duration,
            render_seconds=row.render_seconds,
            stale=current_hash is not None and row.edl_hash != current_hash,
            created_at=row.created_at,
        )


class RevisionOut(BaseModel):
    number: int
    created_at: datetime


class ClipOut(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    id: str
    video_id: str
    video_title: str
    title: str
    candidate: CandidateOut | None
    revision: int | None
    edl: dict[str, Any] | None
    duration: float | None
    preview: Preview | None
    revisions: list[RevisionOut]
    steps: list[StepOut]
    renders: list[RenderOut]
    created_at: datetime


def clip_out(clip: Clip, candidate: Candidate | None, steps: list[PipelineStep]) -> ClipOut:
    revision = clip.revisions[-1] if clip.revisions else None
    preview = build_preview(Edl.model_validate(revision.edl)) if revision is not None else None
    duration = round(preview.duration, 2) if preview is not None else None
    return ClipOut(
        id=clip.id,
        video_id=clip.video_id,
        video_title=clip.video.title,
        title=clip.title,
        candidate=CandidateOut.of(candidate, clip.id) if candidate else None,
        revision=revision.number if revision else None,
        edl=revision.edl if revision else None,
        duration=duration,
        preview=preview,
        revisions=[RevisionOut(number=r.number, created_at=r.created_at) for r in clip.revisions[-30:]],
        steps=[StepOut.of(s) for s in steps],
        renders=[RenderOut.of(r, revision.edl_hash if revision else None) for r in reversed(clip.renders)],
        created_at=clip.created_at,
    )


class CostBucket(BaseModel):
    key: str
    label: str
    cost_usd: float
    calls: int


class CallOut(BaseModel):
    id: str
    video_id: str | None
    step: str
    task: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    audio_seconds: float
    cost_usd: float
    duration_ms: int
    ok: bool
    error: str | None
    created_at: datetime


class CostsOut(BaseModel):
    total_usd: float
    by_video: list[CostBucket]
    by_model: list[CostBucket]
    by_step: list[CostBucket]
    recent: list[CallOut]


class LoginIn(BaseModel):
    password: str


class MeOut(BaseModel):
    authenticated: bool
    auth_enabled: bool


class TaskModelOut(BaseModel):
    task: str
    provider: str
    model: str


class ConfigOut(BaseModel):
    models: list[TaskModelOut]
    pricing_verified_at: str
    clip_min_seconds: float
    clip_max_seconds: float
    budget_per_video: float
    source_retention_days: int
    weights: dict[str, float]
    caption_presets: list[CaptionPreset]
