"""SQLAlchemy models. Postgres in production; JSON columns degrade to JSON on SQLite for tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Json = JSON().with_variant(JSONB(), "postgresql")


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    source_kind: Mapped[str] = mapped_column(String(16))  # youtube | drive | url | local
    source_url: Mapped[str] = mapped_column(Text)
    # Stable identity of the content, used as the cache key ("youtube:<id>", "drive:<id>:<md5>",
    # "sha256:<hash>"). Re-ingesting the same source reuses transcript and analysis.
    source_key: Mapped[str | None] = mapped_column(String(200), index=True)
    title: Mapped[str] = mapped_column(Text, default="")
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    language: Mapped[str | None] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(Text, default="")
    chapters: Mapped[list[dict[str, Any]]] = mapped_column(Json, default=list)
    budget_usd: Mapped[float | None] = mapped_column(Float)
    source_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    steps: Mapped[list[PipelineStep]] = relationship(back_populates="video", cascade="all, delete-orphan")
    assets: Mapped[list[Asset]] = relationship(back_populates="video", cascade="all, delete-orphan")
    candidates: Mapped[list[Candidate]] = relationship(back_populates="video", cascade="all, delete-orphan")
    clips: Mapped[list[Clip]] = relationship(back_populates="video", cascade="all, delete-orphan")


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("video_id", "kind", "ref"),)

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # source | proxy | hls | audio | sprite | render
    ref: Mapped[str] = mapped_column(String(32), default="")  # e.g. render id
    path: Mapped[str] = mapped_column(Text)  # relative to the storage root
    size: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict[str, Any]] = mapped_column(Json, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    video: Mapped[Video] = relationship(back_populates="assets")


class PipelineStep(Base):
    __tablename__ = "pipeline_steps"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    clip_id: Mapped[str | None] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"), index=True)
    render_id: Mapped[str | None] = mapped_column(String(16))
    step: Mapped[str] = mapped_column(String(24))
    # pending | queued | running | done | failed
    status: Mapped[str] = mapped_column(String(16), default="pending")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    artifact_id: Mapped[str | None] = mapped_column(String(16))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    video: Mapped[Video] = relationship(back_populates="steps")


class Artifact(Base):
    """Cached step output keyed by content identity and input hash."""

    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("source_key", "step", "input_hash"),)

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    source_key: Mapped[str] = mapped_column(String(200), index=True)
    step: Mapped[str] = mapped_column(String(24))
    input_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(Json)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Candidate(Base):
    __tablename__ = "candidates"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    start_line: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    first_word: Mapped[int] = mapped_column(Integer)
    last_word: Mapped[int] = mapped_column(Integer)
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[float] = mapped_column(Float)
    title: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    first_pass_score: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[int | None] = mapped_column(Integer)  # 0-100 after ranking
    criteria: Mapped[dict[str, int] | None] = mapped_column(Json)
    hook_text: Mapped[str] = mapped_column(Text, default="")
    why: Mapped[str] = mapped_column(Text, default="")
    copy: Mapped[dict[str, Any]] = mapped_column(Json, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="new")  # new | accepted | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    video: Mapped[Video] = relationship(back_populates="candidates")


class Clip(Base):
    __tablename__ = "clips"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[str | None] = mapped_column(String(16), index=True)
    title: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    video: Mapped[Video] = relationship(back_populates="clips")
    revisions: Mapped[list[ClipRevision]] = relationship(
        back_populates="clip", cascade="all, delete-orphan", order_by="ClipRevision.number"
    )
    renders: Mapped[list[Render]] = relationship(
        back_populates="clip", cascade="all, delete-orphan", order_by="Render.created_at"
    )


class ClipRevision(Base):
    __tablename__ = "clip_revisions"
    __table_args__ = (UniqueConstraint("clip_id", "number"),)

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    clip_id: Mapped[str] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    edl: Mapped[dict[str, Any]] = mapped_column(Json)
    edl_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    clip: Mapped[Clip] = relationship(back_populates="revisions")


class Render(Base):
    __tablename__ = "renders"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    clip_id: Mapped[str] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"), index=True)
    revision_id: Mapped[str] = mapped_column(String(16))
    edl_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued | running | done | failed
    path: Mapped[str | None] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer, default=0)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    render_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    clip: Mapped[Clip] = relationship(back_populates="renders")


class ModelCall(Base):
    __tablename__ = "model_calls"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    video_id: Mapped[str | None] = mapped_column(String(16), index=True)
    step_id: Mapped[str | None] = mapped_column(String(16), index=True)
    step: Mapped[str] = mapped_column(String(24), default="")
    task: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    audio_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
