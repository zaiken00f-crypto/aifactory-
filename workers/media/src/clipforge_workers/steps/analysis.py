"""transcribe, signals, understand and rank: everything that turns a video into scored candidates."""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete, select

from clipforge_core.analysis import RANK_PROMPT, UNDERSTAND_PROMPT, run_rank, run_understand
from clipforge_core.llm.pricing import stt_cost
from clipforge_core.llm.router import BudgetExceeded, CallRecord
from clipforge_core.selection import Boundaries, RawCandidate, ResolvedCandidate, virality_score
from clipforge_core.signals import Signals
from clipforge_core.stt.providers import STTError, make_stt
from clipforge_core.transcript.lines import build_lines
from clipforge_core.transcript.models import Transcript
from clipforge_platform.accounting import check_video_budget, get_config, record_call
from clipforge_platform.db import session_scope
from clipforge_platform.models import Asset, Candidate, Clip, Video, new_id
from clipforge_workers.ffmpeg_utils import capture_stderr
from clipforge_workers.runner import StepContext, StepFailed, handler

ENERGY_HOP = 0.5
ENERGY_RATE = 8000


def _asset_path(ctx: StepContext, kind: str) -> Path:
    with session_scope() as session:
        asset = session.scalar(select(Asset).where(Asset.video_id == ctx.video_id, Asset.kind == kind))
        if asset is None:
            raise StepFailed(f"'{kind}' file is missing; re-run the proxy step")
        return ctx.storage.path(asset.path)


def _duration(ctx: StepContext) -> float:
    with session_scope() as session:
        video = session.get(Video, ctx.video_id)
        return video.duration if video else 0.0


# --- transcribe ----------------------------------------------------------------------


@handler("transcribe")
def transcribe(ctx: StepContext) -> None:
    config = get_config()
    cfg = config.models.tasks["transcribe"]
    audio = _asset_path(ctx, "audio")
    duration = _duration(ctx)

    def compute() -> dict[str, Any]:
        estimate = stt_cost(config.pricing, cfg.model, duration)
        try:
            check_video_budget(ctx.video_id, estimate)
        except BudgetExceeded as exc:
            raise StepFailed(str(exc)) from exc
        env = {
            "ELEVENLABS_API_KEY": ctx.settings.elevenlabs_api_key,
            "SONIOX_API_KEY": ctx.settings.soniox_api_key,
            "CLIPFORGE_FAKE_STT_SECONDS": str(duration),
        }
        ctx.progress(0.05, f"Transcribing with {cfg.provider}/{cfg.model}")
        started = time.monotonic()
        try:
            transcript = make_stt(cfg.provider, env=env).transcribe(audio, cfg)
        except STTError as exc:
            _record_stt(ctx, cfg.provider, cfg.model, 0.0, 0.0, started, error=str(exc))
            raise StepFailed(str(exc)) from exc
        if not transcript.words:
            raise StepFailed("the transcript is empty: no speech was recognised")
        transcript.duration = duration
        _record_stt(ctx, cfg.provider, cfg.model, duration, estimate, started)
        return transcript.model_dump()

    payload = ctx.cached_or_compute(
        {
            "provider": cfg.provider,
            "model": cfg.model,
            "language": cfg.language,
            "secondary": cfg.secondary_languages,
            "diarize": cfg.diarize,
        },
        compute,
    )
    language = payload.get("language")
    if language:
        with session_scope() as session:
            video = session.get(Video, ctx.video_id)
            if video is not None and not video.language:
                video.language = language


def _record_stt(
    ctx: StepContext,
    provider: str,
    model: str,
    seconds: float,
    cost: float,
    started: float,
    error: str | None = None,
) -> None:
    record_call(
        ctx.video_id,
        ctx.step_id,
        ctx.step,
        CallRecord(
            task="transcribe",
            provider=provider,
            model=model,
            input_tokens=0,
            output_tokens=0,
            cache_read_tokens=0,
            cache_write_tokens=0,
            audio_seconds=seconds,
            cost_usd=cost,
            duration_ms=int((time.monotonic() - started) * 1000),
            ok=error is None,
            error=error,
        ),
    )


# --- signals -------------------------------------------------------------------------

_SILENCE_START = re.compile(r"silence_start: (-?[\d.]+)")
_SILENCE_END = re.compile(r"silence_end: (-?[\d.]+)")
_PTS_TIME = re.compile(r"pts_time:([\d.]+)")


def detect_silences(audio: Path) -> list[tuple[float, float]]:
    log = capture_stderr(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-i",
            str(audio),
            "-af",
            "silencedetect=noise=-32dB:d=0.4",
            "-f",
            "null",
            "-",
        ]
    )
    silences: list[tuple[float, float]] = []
    start: float | None = None
    for line in log.splitlines():
        if m := _SILENCE_START.search(line):
            start = max(0.0, float(m.group(1)))
        elif (m := _SILENCE_END.search(line)) and start is not None:
            silences.append((round(start, 3), round(float(m.group(1)), 3)))
            start = None
    return silences


def measure_energy(audio: Path) -> list[float]:
    raw = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-i",
            str(audio),
            "-ac",
            "1",
            "-ar",
            str(ENERGY_RATE),
            "-f",
            "s16le",
            "-loglevel",
            "error",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    hop = int(ENERGY_RATE * ENERGY_HOP)
    usable = (len(samples) // hop) * hop
    if usable == 0:
        return []
    rms = np.sqrt(np.mean(samples[:usable].reshape(-1, hop) ** 2, axis=1))
    return [round(float(v), 1) for v in 20 * np.log10(np.maximum(rms, 1e-5))]


def detect_scene_cuts(proxy: Path, threshold: float = 0.32) -> list[float]:
    log = capture_stderr(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-i",
            str(proxy),
            "-an",
            "-vf",
            f"scale=320:-2,select='gt(scene,{threshold})',showinfo",
            "-f",
            "null",
            "-",
        ]
    )
    return [round(float(m.group(1)), 3) for m in _PTS_TIME.finditer(log)]


@handler("signals")
def signals(ctx: StepContext) -> None:
    audio = _asset_path(ctx, "audio")
    proxy = _asset_path(ctx, "proxy")

    def compute() -> dict[str, Any]:
        ctx.progress(0.05, "Detecting silence")
        silences = detect_silences(audio)
        ctx.progress(0.25, "Measuring loudness")
        energy = measure_energy(audio)
        ctx.progress(0.4, "Detecting scene cuts")
        cuts = detect_scene_cuts(proxy)
        return Signals(
            scene_cuts=cuts, silences=silences, energy_hop=ENERGY_HOP, energy_db=energy
        ).model_dump()

    ctx.cached_or_compute({"version": 1}, compute)


# --- understand ----------------------------------------------------------------------


def _candidate_key(start_line: int, end_line: int) -> str:
    """Stable id for the LLM and the cache; database ids change between runs."""
    return f"c{start_line}-{end_line}"


@handler("understand")
def understand(ctx: StepContext) -> None:
    config = get_config()
    cfg = config.models.tasks["understand"]
    transcript_id, transcript_payload = ctx.artifact_of("transcribe")
    _, signals_payload = ctx.artifact_of("signals")
    transcript = Transcript.model_validate(transcript_payload)
    sig = Signals.model_validate(signals_payload)
    lines = build_lines(transcript.words)

    def compute() -> dict[str, Any]:
        ctx.progress(0.1, f"Finding moments with {cfg.model}")
        episode = _guard(
            lambda: run_understand(
                ctx.router(), config, ctx.settings.prompts_dir, lines, transcript.words, sig
            )
        )
        return {
            "language": episode.language,
            "summary": episode.summary,
            "chapters": [c.model_dump() for c in episode.chapters],
            "candidates": [c.model_dump() for c in episode.candidates],
        }

    payload = ctx.cached_or_compute(
        {
            "transcript": transcript_id,
            "provider": cfg.provider,
            "model": cfg.model,
            "prompt": UNDERSTAND_PROMPT,
            "policy": config.platforms.clip.model_dump(),
        },
        compute,
    )

    with session_scope() as session:
        video = session.get(Video, ctx.video_id)
        assert video is not None
        if payload["language"] and payload["language"] != "und":
            video.language = payload["language"]
        video.summary = payload["summary"]
        video.chapters = [
            {**ch, "start": lines[min(ch["start_line"], len(lines) - 1)].start if lines else 0.0}
            for ch in payload["chapters"]
        ]
        # Replace earlier candidates, but keep the ones that already became clips.
        used = select(Clip.candidate_id).where(Clip.video_id == ctx.video_id, Clip.candidate_id.is_not(None))
        session.execute(
            delete(Candidate).where(Candidate.video_id == ctx.video_id, Candidate.id.not_in(used))
        )
        kept = {
            (row.start_line, row.end_line)
            for row in session.scalars(select(Candidate).where(Candidate.video_id == ctx.video_id))
        }
        for item in payload["candidates"]:
            cand = ResolvedCandidate.model_validate(item)
            if (cand.raw.start_line, cand.raw.end_line) in kept:
                continue
            session.add(
                Candidate(
                    id=new_id(),
                    video_id=ctx.video_id,
                    start_line=cand.raw.start_line,
                    end_line=cand.raw.end_line,
                    first_word=cand.bounds.first_word,
                    last_word=cand.bounds.last_word,
                    start=cand.bounds.start,
                    end=cand.bounds.end,
                    title=cand.raw.title,
                    reason=cand.raw.reason,
                    text=cand.text,
                    first_pass_score=max(0, min(100, cand.raw.score)),
                )
            )


# --- rank ----------------------------------------------------------------------------


@handler("rank")
def rank(ctx: StepContext) -> None:
    config = get_config()
    cfg = config.models.tasks["rank"]
    understand_id, _ = ctx.artifact_of("understand")
    _, transcript_payload = ctx.artifact_of("transcribe")
    _, signals_payload = ctx.artifact_of("signals")
    transcript = Transcript.model_validate(transcript_payload)
    lines = build_lines(transcript.words)

    with session_scope() as session:
        video = session.get(Video, ctx.video_id)
        assert video is not None
        language, summary = video.language or "und", video.summary
        rows = session.scalars(
            select(Candidate)
            .where(Candidate.video_id == ctx.video_id, Candidate.status != "rejected")
            .order_by(Candidate.first_pass_score.desc())
            .limit(cfg.shortlist)
        ).all()
        shortlist = [
            (
                _candidate_key(row.start_line, row.end_line),
                ResolvedCandidate(
                    raw=RawCandidate(
                        start_line=row.start_line,
                        end_line=row.end_line,
                        title=row.title,
                        reason=row.reason,
                        score=row.first_pass_score,
                    ),
                    bounds=Boundaries(
                        start=row.start, end=row.end, first_word=row.first_word, last_word=row.last_word
                    ),
                    text=row.text,
                ),
            )
            for row in rows
        ]
    if not shortlist:
        return

    def compute() -> dict[str, Any]:
        ctx.progress(0.1, f"Scoring {len(shortlist)} candidates with {cfg.model}")
        ranked = _guard(
            lambda: run_rank(
                ctx.router(),
                config,
                ctx.settings.prompts_dir,
                lines,
                Signals.model_validate(signals_payload),
                shortlist,
                language=language,
                summary=summary,
            )
        )
        return {key: clip.model_dump() for key, clip in ranked.items()}

    payload = ctx.cached_or_compute(
        {
            "understand": understand_id,
            "provider": cfg.provider,
            "model": cfg.model,
            "prompt": RANK_PROMPT,
            "shortlist": [key for key, _ in shortlist],
        },
        compute,
    )

    from clipforge_core.selection import RankedClip

    with session_scope() as session:
        for row in session.scalars(select(Candidate).where(Candidate.video_id == ctx.video_id)):
            item = payload.get(_candidate_key(row.start_line, row.end_line))
            if item is None:
                continue
            clip = RankedClip.model_validate(item)
            row.criteria = clip.scores.model_dump()
            row.score = virality_score(clip.scores, config.platforms.weights)
            row.hook_text = clip.hook_text
            row.why = clip.why
            row.copy = {
                "youtube_shorts": clip.youtube_shorts.model_dump(),
                "tiktok": clip.tiktok.model_dump(),
                "reels": clip.reels.model_dump(),
            }


def _guard[T](fn: Callable[[], T]) -> T:
    """Turn expected model-layer failures into user-facing step errors."""
    from clipforge_core.llm.base import LLMError
    from clipforge_core.llm.pricing import UnknownPrice

    try:
        return fn()
    except (BudgetExceeded, LLMError, UnknownPrice) as exc:
        raise StepFailed(str(exc)) from exc
    except Exception as exc:
        if "API key" in str(exc) or "api_key" in str(exc) or "credentials" in str(exc).lower():
            raise StepFailed(f"model provider credentials are missing or invalid: {exc}") from exc
        raise
