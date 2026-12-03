"""Thin wrappers around the ffmpeg and ffprobe binaries."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


class FFmpegError(RuntimeError):
    pass


@dataclass(frozen=True)
class Probe:
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


def probe(path: Path) -> Probe:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise FFmpegError(f"ffprobe failed for {path.name}: {result.stderr.strip()[-400:]}")
    data = json.loads(result.stdout)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if video is None:
        raise FFmpegError(f"{path.name} has no video stream")
    num, _, den = (video.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den) if den and float(den) else 0.0
    width, height = int(video["width"]), int(video["height"])
    rotation = abs(int(float((video.get("side_data_list") or [{}])[0].get("rotation", 0) or 0)))
    if rotation in (90, 270):
        width, height = height, width
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0.0)
    return Probe(duration=duration, width=width, height=height, fps=fps, has_audio=audio is not None)


def run_ffmpeg(
    args: list[str],
    *,
    duration: float | None = None,
    on_progress: Callable[[float], None] | None = None,
) -> None:
    """Run ffmpeg. With ``-progress pipe:1`` in ``args`` and a duration, report 0..1 progress."""
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert process.stdout is not None and process.stderr is not None
    for line in process.stdout:
        if on_progress and duration and line.startswith("out_time_us="):
            value = line.split("=", 1)[1].strip()
            if value.lstrip("-").isdigit():
                on_progress(max(0.0, min(1.0, int(value) / 1_000_000 / duration)))
    stderr = process.stderr.read()
    if process.wait() != 0:
        raise FFmpegError(f"ffmpeg exited with {process.returncode}: {stderr.strip()[-800:]}")


def capture_stderr(args: list[str]) -> str:
    """Run an analysis-only ffmpeg command and return its stderr log."""
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise FFmpegError(f"ffmpeg exited with {result.returncode}: {result.stderr.strip()[-800:]}")
    return result.stderr
