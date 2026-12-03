"""Classify and validate a source URL before anything is fetched.

Only known hosts are accepted, which doubles as SSRF protection: the service never
fetches an arbitrary URL supplied through the UI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com"}
_DRIVE_HOSTS = {"drive.google.com", "docs.google.com"}
_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_DRIVE_ID = re.compile(r"^[A-Za-z0-9_-]{20,}$")


class SourceError(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    kind: str  # youtube | drive | local
    ref: str  # video id, file id or absolute path
    url: str


def classify_source(url: str, *, allow_local: bool = False) -> Source:
    raw = url.strip()
    if allow_local and (raw.startswith("/") or raw.startswith("file://")):
        path = Path(raw.removeprefix("file://"))
        if not path.is_file():
            raise SourceError(f"local file not found: {path}")
        return Source("local", str(path.resolve()), raw)

    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise SourceError("only https links to YouTube or Google Drive are supported")

    if host in _YOUTUBE_HOSTS:
        video_id = ""
        if host == "youtu.be":
            video_id = parsed.path.strip("/").split("/")[0]
        elif parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in {"shorts", "live", "embed"}:
                video_id = parts[1]
        if not _YOUTUBE_ID.match(video_id):
            raise SourceError("could not find a YouTube video id in the link")
        return Source("youtube", video_id, f"https://www.youtube.com/watch?v={video_id}")

    if host in _DRIVE_HOSTS:
        match = re.search(r"/d/([A-Za-z0-9_-]+)", parsed.path)
        file_id = match.group(1) if match else parse_qs(parsed.query).get("id", [""])[0]
        if not _DRIVE_ID.match(file_id):
            raise SourceError("could not find a Google Drive file id in the link")
        return Source("drive", file_id, raw)

    raise SourceError("only links to YouTube or Google Drive are supported")
