"""proxy: light 480p copy, HLS for the player, mono audio for STT and a thumbnail sprite."""

from __future__ import annotations

import math

from sqlalchemy import select

from clipforge_platform.db import session_scope
from clipforge_platform.models import Asset, Video
from clipforge_platform.storage import video_dir
from clipforge_workers.ffmpeg_utils import run_ffmpeg
from clipforge_workers.runner import StepContext, StepFailed, handler
from clipforge_workers.steps.ingest import _upsert_asset

SPRITE_INTERVAL = 10  # seconds between thumbnails
SPRITE_COLS = 10
THUMB_W, THUMB_H = 160, 90


@handler("proxy")
def proxy(ctx: StepContext) -> None:
    with session_scope() as session:
        video = session.get(Video, ctx.video_id)
        source = session.scalar(select(Asset).where(Asset.video_id == ctx.video_id, Asset.kind == "source"))
        if video is None or source is None:
            raise StepFailed("source file is missing; re-run ingest")
        duration = video.duration
        source_path = ctx.storage.path(source.path)

    base = video_dir(ctx.video_id)
    folder = ctx.storage.ensure_dir(base)
    proxy_path = folder / "proxy.mp4"
    audio_path = folder / "audio.mp3"
    hls_dir = ctx.storage.ensure_dir(f"{base}/hls")
    sprite_path = folder / "sprite.jpg"

    # One decode of the source produces both the proxy and the STT audio.
    run_ffmpeg(
        [
            "ffmpeg",
            "-hide_banner",
            "-y",
            "-nostdin",
            "-i",
            str(source_path),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-vf",
            "scale=-2:480",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "27",
            "-g",
            "48",
            "-keyint_min",
            "48",
            "-sc_threshold",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(proxy_path),
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "48k",
            str(audio_path),
            "-progress",
            "pipe:1",
            "-loglevel",
            "error",
        ],
        duration=duration,
        on_progress=lambda f: ctx.progress(f * 0.85, "Encoding proxy"),
    )

    ctx.progress(0.87, "Packaging HLS")
    for old in hls_dir.glob("*"):
        old.unlink()
    run_ffmpeg(
        [
            "ffmpeg",
            "-hide_banner",
            "-y",
            "-nostdin",
            "-i",
            str(proxy_path),
            "-c",
            "copy",
            "-f",
            "hls",
            "-hls_time",
            "4",
            "-hls_playlist_type",
            "vod",
            "-hls_segment_filename",
            str(hls_dir / "seg_%05d.ts"),
            "-loglevel",
            "error",
            str(hls_dir / "index.m3u8"),
        ]
    )

    ctx.progress(0.92, "Building thumbnails")
    count = max(1, math.ceil(duration / SPRITE_INTERVAL))
    rows = math.ceil(count / SPRITE_COLS)
    run_ffmpeg(
        [
            "ffmpeg",
            "-hide_banner",
            "-y",
            "-nostdin",
            "-i",
            str(proxy_path),
            "-an",
            "-vf",
            (
                f"fps=1/{SPRITE_INTERVAL},"
                f"scale={THUMB_W}:{THUMB_H}:force_original_aspect_ratio=decrease,"
                f"pad={THUMB_W}:{THUMB_H}:(ow-iw)/2:(oh-ih)/2,tile={SPRITE_COLS}x{rows}"
            ),
            "-frames:v",
            "1",
            "-q:v",
            "5",
            "-loglevel",
            "error",
            str(sprite_path),
        ]
    )

    with session_scope() as session:
        _upsert_asset(session, ctx.video_id, "proxy", f"{base}/proxy.mp4", proxy_path.stat().st_size)
        _upsert_asset(session, ctx.video_id, "audio", f"{base}/audio.mp3", audio_path.stat().st_size)
        _upsert_asset(session, ctx.video_id, "hls", f"{base}/hls/index.m3u8", ctx.storage.size(f"{base}/hls"))
        _upsert_asset(
            session,
            ctx.video_id,
            "sprite",
            f"{base}/sprite.jpg",
            sprite_path.stat().st_size,
            interval=SPRITE_INTERVAL,
            cols=SPRITE_COLS,
            rows=rows,
            width=THUMB_W,
            height=THUMB_H,
            count=count,
        )
