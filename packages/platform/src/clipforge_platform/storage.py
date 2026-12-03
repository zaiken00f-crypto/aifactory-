"""File storage behind a small interface.

The MVP stores everything on the server's disk: sources are short-lived (deleted after
``source_retention_days``) and one user does not need a CDN. The interface is what an
S3/R2 implementation would have to provide later.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from clipforge_platform.settings import get_settings


class Storage:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, relative: str) -> Path:
        """Absolute path for a storage key. Rejects keys that escape the root."""
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root.resolve()):
            raise ValueError(f"storage key escapes the root: {relative}")
        return target

    def ensure_dir(self, relative: str) -> Path:
        target = self.path(relative)
        target.mkdir(parents=True, exist_ok=True)
        return target

    def exists(self, relative: str) -> bool:
        return self.path(relative).exists()

    def size(self, relative: str) -> int:
        target = self.path(relative)
        if target.is_dir():
            return sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
        return target.stat().st_size if target.exists() else 0

    def delete(self, relative: str) -> None:
        target = self.path(relative)
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        else:
            target.unlink(missing_ok=True)


def get_storage() -> Storage:
    root = get_settings().data_dir
    root.mkdir(parents=True, exist_ok=True)
    return Storage(root)


def video_dir(video_id: str) -> str:
    return f"videos/{video_id}"
