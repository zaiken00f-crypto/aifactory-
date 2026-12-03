"""Whole pipeline in-process: real ffmpeg, fake speech-to-text and language models."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    path = tmp_path / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=100",
            "-f", "lavfi", "-i", "sine=frequency=330:duration=100",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(path),
        ],
        check=True,
    )  # fmt: skip
    return path


def _drain(queue: list[tuple[str, str]]) -> None:
    from clipforge_workers import runner

    while queue:
        step_id, _ = queue.pop(0)
        runner.run_step(step_id)


def test_video_to_rendered_clip(
    env: list[tuple[str, str]], sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from clipforge_platform import pipeline
    from clipforge_platform.db import session_scope
    from clipforge_platform.models import (
        Candidate,
        Clip,
        ClipRevision,
        ModelCall,
        PipelineStep,
        Render,
        Video,
        new_id,
    )  # fmt: skip
    from clipforge_platform.storage import get_storage
    from clipforge_workers import (
        actors,  # noqa: F401  (registers step handlers)
        runner,
    )

    monkeypatch.setattr(runner, "dispatch", env.extend)

    with session_scope() as session:
        video = Video(id=new_id(), source_kind="local", source_url=str(sample))
        session.add(video)
        session.flush()
        env.extend(pipeline.create_video_pipeline(session, video))
        video_id = video.id
    _drain(env)

    with session_scope() as session:
        steps = {
            s.step: s for s in session.scalars(select(PipelineStep).where(PipelineStep.video_id == video_id))
        }
        assert {name: s.status for name, s in steps.items()} == dict.fromkeys(pipeline.VIDEO_STEPS, "done"), {
            name: s.error for name, s in steps.items()
        }
        calls = list(session.scalars(select(ModelCall).where(ModelCall.video_id == video_id)))
        assert {c.task for c in calls} == {"transcribe", "understand", "rank"}
        candidates = list(session.scalars(select(Candidate).where(Candidate.video_id == video_id)))
        assert candidates and all(c.score is not None and 15 <= c.end - c.start <= 90 for c in candidates)
        clip = Clip(id=new_id(), video_id=video_id, candidate_id=candidates[0].id, title=candidates[0].title)
        session.add(clip)
        session.flush()
        env.extend(pipeline.create_edit_step(session, clip))
        clip_id = clip.id
    _drain(env)

    with session_scope() as session:
        revision = session.scalar(select(ClipRevision).where(ClipRevision.clip_id == clip_id))
        assert revision is not None and revision.edl["segments"]
        stored = session.get(Clip, clip_id)
        assert stored is not None
        render = Render(id=new_id(), clip_id=clip_id, revision_id=revision.id, edl_hash=revision.edl_hash)
        session.add(render)
        session.flush()
        env.extend(pipeline.create_render_step(session, stored, render))
        render_id = render.id
    _drain(env)

    with session_scope() as session:
        done = session.get(Render, render_id)
        assert done is not None and done.status == "done" and done.path
        output = get_storage().path(done.path)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0", str(output)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert probe.stdout.strip() == "1080,1920"

    # Retrying an unchanged step must hit the artifact cache and add no model calls.
    with session_scope() as session:
        step = session.scalar(
            select(PipelineStep).where(PipelineStep.video_id == video_id, PipelineStep.step == "understand")
        )
        assert step is not None
        env.extend(pipeline.retry_step(session, step))
    _drain(env)
    with session_scope() as session:
        assert len(list(session.scalars(select(ModelCall).where(ModelCall.video_id == video_id)))) == len(
            calls
        )
