"""ingest: fetch the source (YouTube, Google Drive or a local file) and record its metadata."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import structlog
from sqlalchemy import select

from clipforge_platform.db import session_scope
from clipforge_platform.models import Asset, Video, new_id, now
from clipforge_platform.sources import Source, SourceError, classify_source
from clipforge_platform.storage import video_dir
from clipforge_workers.ffmpeg_utils import probe
from clipforge_workers.runner import StepContext, StepFailed, handler

log = structlog.get_logger()
DRIVE_API = "https://www.googleapis.com/drive/v3/files"


@handler("ingest")
def ingest(ctx: StepContext) -> None:
    purge_expired_sources(ctx)
    with session_scope() as session:
        video = session.get(Video, ctx.video_id)
        if video is None:
            raise StepFailed("video not found")
        url = video.source_url
    try:
        source = classify_source(url, allow_local=ctx.settings.allow_local_sources)
    except SourceError as exc:
        raise StepFailed(str(exc)) from exc

    folder = ctx.storage.ensure_dir(video_dir(ctx.video_id))
    for stale in folder.glob("source.*"):
        stale.unlink()

    if source.kind == "youtube":
        path, title, key = _fetch_youtube(ctx, source, folder)
    elif source.kind == "drive":
        path, title, key = _fetch_drive(ctx, source, folder)
    else:
        path, title, key = _fetch_local(ctx, source, folder)

    ctx.progress(0.97, "Reading metadata")
    info = probe(path)
    if not info.has_audio:
        raise StepFailed("the source has no audio track; nothing to transcribe")
    if info.duration <= 0:
        raise StepFailed("could not determine the duration of the source")

    relative = str(path.relative_to(ctx.storage.root))
    with session_scope() as session:
        video = session.get(Video, ctx.video_id)
        assert video is not None
        video.source_kind = source.kind
        video.source_key = key
        video.title = video.title or title
        video.duration = info.duration
        video.width = info.width
        video.height = info.height
        video.source_deleted = False
        _upsert_asset(session, ctx.video_id, "source", relative, path.stat().st_size)


def _upsert_asset(session: Any, video_id: str, kind: str, path: str, size: int, **meta: Any) -> None:
    asset = session.scalar(
        select(Asset).where(Asset.video_id == video_id, Asset.kind == kind, Asset.ref == "")
    )
    if asset is None:
        asset = Asset(id=new_id(), video_id=video_id, kind=kind, ref="", path=path)
        session.add(asset)
    asset.path = path
    asset.size = size
    asset.meta = meta


def _fetch_youtube(ctx: StepContext, source: Source, folder: Path) -> tuple[Path, str, str]:
    import yt_dlp

    def hook(status: dict[str, Any]) -> None:
        if status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            if total:
                ctx.progress(0.95 * status.get("downloaded_bytes", 0) / total, "Downloading from YouTube")

    height = ctx.settings.max_source_height
    options: dict[str, Any] = {
        "outtmpl": str(folder / "source.%(ext)s"),
        # Prefer H.264 + AAC so the proxy and render steps decode quickly everywhere.
        "format": (
            f"bv*[vcodec^=avc1][height<={height}]+ba[ext=m4a]/"
            f"b[ext=mp4][height<={height}]/bv*[height<={height}]+ba/b"
        ),
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "retries": 5,
        "fragment_retries": 5,
    }
    if ctx.settings.ytdlp_proxy:
        options["proxy"] = ctx.settings.ytdlp_proxy
    if ctx.settings.ytdlp_pot_base_url:
        options["extractor_args"] = {"youtubepot-bgutilhttp": {"base_url": [ctx.settings.ytdlp_pot_base_url]}}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(source.url, download=True)
    except yt_dlp.utils.DownloadError as exc:
        raise StepFailed(
            "YouTube refused the download. From a datacenter IP this usually means the address "
            "is blocked: set YTDLP_PROXY (residential proxy) and YTDLP_POT_BASE_URL, or put the "
            f"file on Google Drive and paste that link instead. Details: {str(exc)[-300:]}"
        ) from exc
    files = sorted(folder.glob("source.*"))
    if not files:
        raise StepFailed("yt-dlp finished without producing a file")
    return files[0], str(info.get("title") or source.ref), f"youtube:{source.ref}"


def _fetch_drive(ctx: StepContext, source: Source, folder: Path) -> tuple[Path, str, str]:
    key = ctx.settings.google_drive_api_key
    if not key:
        raise StepFailed("GOOGLE_DRIVE_API_KEY is not set; it is required for Google Drive links")
    params = {"key": key, "supportsAllDrives": "true"}
    with httpx.Client(timeout=httpx.Timeout(60.0, read=300.0), follow_redirects=True) as client:
        meta = client.get(
            f"{DRIVE_API}/{source.ref}",
            params={**params, "fields": "name,size,md5Checksum,mimeType"},
        )
        if meta.status_code == 404:
            raise StepFailed(
                "Google Drive file not found. Share it as 'Anyone with the link can view' and retry."
            )
        if meta.status_code >= 400:
            raise StepFailed(f"Google Drive API error {meta.status_code}: {meta.text[:300]}")
        info = meta.json()
        if not str(info.get("mimeType", "")).startswith("video/"):
            raise StepFailed(f"the Drive file is not a video ({info.get('mimeType')})")
        name = str(info.get("name") or source.ref)
        total = int(info.get("size") or 0)
        target = folder / f"source{Path(name).suffix.lower() or '.mp4'}"
        done = 0
        # Resume with Range requests so a dropped connection does not restart a 10 GB file.
        for _attempt in range(8):
            headers = {"Range": f"bytes={done}-"} if done else {}
            try:
                with client.stream(
                    "GET", f"{DRIVE_API}/{source.ref}", params={**params, "alt": "media"}, headers=headers
                ) as response:
                    if response.status_code == 403:
                        raise StepFailed(
                            "Google Drive denied the download (quota exceeded or sharing disabled)."
                        )
                    if response.status_code >= 400:
                        raise StepFailed(f"Google Drive download error {response.status_code}")
                    with target.open("ab" if done else "wb") as fh:
                        for chunk in response.iter_bytes(1024 * 1024):
                            fh.write(chunk)
                            done += len(chunk)
                            if total:
                                ctx.progress(0.95 * done / total, "Downloading from Google Drive")
                if not total or done >= total:
                    break
            except httpx.TransportError:
                log.warning("drive.retry", video_id=ctx.video_id, downloaded=done)
        if total and done < total:
            raise StepFailed("Google Drive download kept failing; try again later")
    identity = info.get("md5Checksum") or str(total)
    return target, Path(name).stem, f"drive:{source.ref}:{identity}"


def _fetch_local(ctx: StepContext, source: Source, folder: Path) -> tuple[Path, str, str]:
    origin = Path(source.ref)
    target = folder / f"source{origin.suffix.lower() or '.mp4'}"
    digest = hashlib.sha256()
    total = origin.stat().st_size
    done = 0
    with origin.open("rb") as src, target.open("wb") as dst:
        while chunk := src.read(4 * 1024 * 1024):
            digest.update(chunk)
            dst.write(chunk)
            done += len(chunk)
            ctx.progress(0.95 * done / max(1, total), "Copying file")
    return target, origin.stem, f"sha256:{digest.hexdigest()}"


def purge_expired_sources(ctx: StepContext) -> int:
    """Delete full-quality sources older than the retention window.

    Proxies, transcripts and analysis stay, so the video remains browsable; rendering a new
    clip from a purged source needs a re-ingest (which reuses every cached step).
    """
    days = ctx.settings.source_retention_days
    if days <= 0:
        return 0
    cutoff = now() - timedelta(days=days)
    removed = 0
    with session_scope() as session:
        rows = session.execute(
            select(Asset, Video)
            .join(Video, Video.id == Asset.video_id)
            .where(Asset.kind == "source", Asset.created_at < cutoff, Video.source_deleted.is_(False))
        ).all()
        for asset, video in rows:
            if video.id == ctx.video_id:
                continue
            ctx.storage.delete(asset.path)
            video.source_deleted = True
            session.delete(asset)
            removed += 1
    if removed:
        log.info("sources.purged", count=removed)
    return removed
