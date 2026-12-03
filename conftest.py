"""Shared fixtures: SQLite database, fake model providers and an inline step queue."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).parent


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, str]]]:
    """Isolated settings; returns the list that collects dispatched (step_id, step) pairs."""
    from clipforge_platform import accounting, db, events, settings, storage
    from clipforge_platform.models import Base

    config_dir = tmp_path / "config"
    shutil.copytree(REPO / "config", config_dir)
    models = yaml.safe_load((config_dir / "models.yaml").read_text())
    models["tasks"]["transcribe"].update(provider="fake", model="fake-stt")
    for task in ("understand", "rank"):
        models["tasks"][task].update(provider="fake", model="fake-llm")
        models["tasks"][task].pop("effort", None)
    models.pop("fallbacks", None)
    (config_dir / "models.yaml").write_text(yaml.safe_dump(models))

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("ALLOW_LOCAL_SOURCES", "true")
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setattr(events, "publish", lambda *a, **k: None)

    def clear() -> None:
        settings.get_settings.cache_clear()
        db.reset_for_tests()
        for fn in (accounting.get_config, storage.get_storage):
            if hasattr(fn, "cache_clear"):
                fn.cache_clear()

    clear()
    Base.metadata.create_all(db.get_engine())
    queued: list[tuple[str, str]] = []
    yield queued
    db.get_engine().dispose()
    clear()
