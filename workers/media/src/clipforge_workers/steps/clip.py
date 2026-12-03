"""edit and render: build the first EDL for an accepted candidate, and execute an EDL."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from sqlalchemy import func, select

from clipforge_core.captions.ass import build_ass
from clipforge_core.captions.cues import build_cues
from clipforge_core.captions.presets import get_preset
from clipforge_core.edl.build import ASPECTS, build_edl
from clipforge_core.edl.schema import Edl, edl_hash
from clipforge_core.edl.timeline import TimeMap
from clipforge_core.framing.track import build_framing
from clipforge_core.render.ffmpeg import build_render_command
from clipforge_core.signals import Signals
from clipforge_core.transcript.models import Transcript
from clipforge_platform.db import session_scope
from clipforge_platform.models import Asset, Candidate, Clip, ClipRevision, Render, Video, new_id
from clipforge_platform.storage import video_dir
from clipforge_workers.faces import sample_faces
from clipforge_workers.ffmpeg_utils import probe, run_ffmpeg
from clipforge_workers.runner import StepContext, StepFailed, handler

# Words and face tracking this far around the candidate are kept, so the editor can extend it.
CONTEXT_SECONDS = 15.0


@handler("edit")
def edit(ctx: StepContext) -> None:
    assert ctx.clip_id is not None
    with session_scope() as session:
        clip = session.get(Clip, ctx.clip_id)
        video = session.get(Video, ctx.video_id)
        candidate = session.get(Candidate, clip.candidate_id) if clip and clip.candidate_id else None
        proxy = session.scalar(select(Asset).where(Asset.video_id == ctx.video_id, Asset.kind == "proxy"))
        if clip is None or video is None or candidate is None or proxy is None:
            raise StepFailed("clip, candidate or proxy is missing")
        start, end = candidate.start, candidate.end
        first_word, last_word = candidate.first_word, candidate.last_word
        hook = candidate.hook_text
        width, height, duration = video.width, video.height, video.duration
        proxy_path = ctx.storage.path(proxy.path)

    _, transcript_payload = ctx.artifact_of("transcribe")
    _, signals_payload = ctx.artifact_of("signals")
    transcript = Transcript.model_validate(transcript_payload)
    signals = Signals.model_validate(signals_payload)

    ctx.progress(0.1, "Tracking faces")
    track_start = max(0.0, start - CONTEXT_SECONDS)
    track_end = min(duration, end + CONTEXT_SECONDS)
    samples = sample_faces(proxy_path, ctx.settings.models_dir, start=track_start, end=track_end)
    out_w, out_h = ASPECTS["9:16"]
    keys = build_framing(
        samples,
        signals.cuts_between(track_start, track_end),
        start=track_start,
        end=track_end,
        src_w=width,
        src_h=height,
        out_w=out_w,
        out_h=out_h,
    )
    ctx.progress(0.8, "Building edit")
    edl = build_edl(
        video_id=ctx.video_id,
        src_width=width,
        src_height=height,
        src_duration=duration,
        words=transcript.words,
        first_word=first_word,
        last_word=last_word,
        clip_start=start,
        clip_end=end,
        framing_keys=keys,
        hook_text=hook,
        cta_text=ctx.settings.cta_text,
        context_seconds=CONTEXT_SECONDS,
    )
    if not edl.segments:
        raise StepFailed("the candidate contains no speech to cut")

    with session_scope() as session:
        number = session.scalar(
            select(func.coalesce(func.max(ClipRevision.number), 0)).where(ClipRevision.clip_id == ctx.clip_id)
        )
        session.add(
            ClipRevision(
                id=new_id(),
                clip_id=ctx.clip_id,
                number=int(number or 0) + 1,
                edl=edl.model_dump(),
                edl_hash=edl_hash(edl),
            )
        )


@handler("render")
def render(ctx: StepContext) -> None:
    assert ctx.clip_id is not None and ctx.render_id is not None
    with session_scope() as session:
        row = session.get(Render, ctx.render_id)
        revision = session.get(ClipRevision, row.revision_id) if row else None
        source = session.scalar(select(Asset).where(Asset.video_id == ctx.video_id, Asset.kind == "source"))
        if row is None or revision is None:
            raise StepFailed("render or clip revision not found")
        if source is None or not ctx.storage.exists(source.path):
            _mark(ctx.render_id, "failed")
            raise StepFailed(
                "the full-quality source was deleted by the retention policy. "
                "Re-run the ingest step to fetch it again; cached analysis is reused."
            )
        row.status = "running"
        edl = Edl.model_validate(revision.edl)
        source_path = ctx.storage.path(source.path)

    timemap = TimeMap(edl.segments)
    preset = get_preset(edl.captions.preset)
    cues = build_cues(edl.words, timemap, preset) if edl.captions.enabled else []
    ass = build_ass(
        cues,
        edl.overlays,
        preset,
        width=edl.output.width,
        height=edl.output.height,
        clip_duration=timemap.duration,
    )

    relative = f"{video_dir(ctx.video_id)}/renders/{ctx.render_id}.mp4"
    ctx.storage.ensure_dir(f"{video_dir(ctx.video_id)}/renders")
    output = ctx.storage.path(relative)
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="clipforge-render-") as tmp:
            ass_file = Path(tmp) / "captions.ass"
            ass_file.write_text(ass, encoding="utf-8")
            command = build_render_command(edl, source=source_path, ass_file=ass_file, output=output)
            run_ffmpeg(
                command,
                duration=timemap.duration,
                on_progress=lambda f: ctx.progress(f * 0.98, "Rendering"),
            )
        info = probe(output)
    except Exception:
        _mark(ctx.render_id, "failed")
        raise

    with session_scope() as session:
        row = session.get(Render, ctx.render_id)
        assert row is not None
        row.status = "done"
        row.path = relative
        row.size = output.stat().st_size
        row.duration = info.duration
        row.render_seconds = round(time.monotonic() - started, 2)
        session.add(
            Asset(
                id=new_id(),
                video_id=ctx.video_id,
                kind="render",
                ref=ctx.render_id,
                path=relative,
                size=row.size,
            )
        )


def _mark(render_id: str, status: str) -> None:
    with session_scope() as session:
        row = session.get(Render, render_id)
        if row is not None:
            row.status = status
