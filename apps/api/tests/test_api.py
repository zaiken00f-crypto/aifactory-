from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from clipforge_platform.sources import SourceError, classify_source


@pytest.fixture
def client(env: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from clipforge_api.main import app
    from clipforge_api.routes import clips, videos

    monkeypatch.setattr(videos, "dispatch", env.extend)
    monkeypatch.setattr(clips, "dispatch", env.extend)
    with TestClient(app) as test_client:
        yield test_client


def test_classify_source_accepts_only_known_hosts() -> None:
    assert classify_source("https://youtu.be/dQw4w9WgXcQ").kind == "youtube"
    assert classify_source("https://www.youtube.com/watch?v=dQw4w9WgXcQ").kind == "youtube"
    assert (
        classify_source("https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456/view").kind
        == "drive"
    )
    for bad in ("http://169.254.169.254/latest", "https://example.com/v.mp4", "/etc/passwd", "ftp://x"):
        with pytest.raises(SourceError):
            classify_source(bad)


def test_video_requires_rights_confirmation(client: TestClient) -> None:
    body = {"url": "https://youtu.be/dQw4w9WgXcQ"}
    assert client.post("/api/v1/videos", json=body).status_code == 422
    assert client.post("/api/v1/videos", json={**body, "url": "https://evil.test/x"}).status_code == 422


def test_create_video_queues_only_the_first_step(client: TestClient, env: list[tuple[str, str]]) -> None:
    response = client.post(
        "/api/v1/videos", json={"url": "https://youtu.be/dQw4w9WgXcQ", "rights_confirmed": True}
    )
    assert response.status_code == 201, response.text
    video = response.json()
    assert [s["step"] for s in video["steps"]] == [
        "ingest",
        "proxy",
        "transcribe",
        "signals",
        "understand",
        "rank",
    ]
    assert [s["status"] for s in video["steps"]] == ["queued", *["pending"] * 5]
    assert [step for _, step in env] == ["ingest"]
    assert video["status"] == "processing"
    assert client.get("/api/v1/videos").json()[0]["id"] == video["id"]
    assert client.get(f"/api/v1/videos/{video['id']}/candidates").json() == []
    assert client.delete(f"/api/v1/videos/{video['id']}").status_code == 204
    assert client.get(f"/api/v1/videos/{video['id']}").status_code == 404


def test_auth_gate(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from clipforge_platform import settings

    monkeypatch.setenv("ADMIN_PASSWORD", "s3cret-pass")
    monkeypatch.setenv("SESSION_SECRET", "x" * 40)
    settings.get_settings.cache_clear()
    assert client.get("/api/v1/videos").status_code == 401
    assert client.post("/api/v1/auth/login", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"password": "s3cret-pass"}).status_code == 200
    assert client.get("/api/v1/videos").status_code == 200
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/videos").status_code == 401


def test_media_refuses_sources_and_traversal(client: TestClient) -> None:
    assert client.get("/api/v1/media/videos/abc/source.mp4").status_code in (403, 404)
    assert client.get("/api/v1/media/../../etc/passwd").status_code in (400, 403, 404)


def test_costs_and_config(client: TestClient) -> None:
    assert client.get("/api/v1/costs").json()["total_usd"] == 0
    config = client.get("/api/v1/config").json()
    assert {m["task"] for m in config["models"]} >= {"transcribe", "understand", "rank"}


def test_edit_and_restore_clip_revisions(client: TestClient) -> None:
    from clipforge_core.edl.build import build_edl
    from clipforge_core.edl.schema import edl_hash
    from clipforge_core.transcript.models import Word
    from clipforge_platform.db import session_scope
    from clipforge_platform.models import Clip, ClipRevision, Video

    words = [Word(text=f"w{i}", start=i * 0.5, end=i * 0.5 + 0.4) for i in range(80)]
    edl = build_edl(
        video_id="vid",
        src_width=1920,
        src_height=1080,
        src_duration=40.0,
        words=words,
        first_word=20,
        last_word=59,
        clip_start=9.9,
        clip_end=30.0,
        framing_keys=[],
        hook_text="Hook",
        cta_text="CTA",
        context_seconds=5.0,
    )
    with session_scope() as session:
        session.add(Video(id="vid", source_kind="local", source_url="x"))
        session.add(Clip(id="clip", video_id="vid", title="t"))
        session.add(
            ClipRevision(id="rev1", clip_id="clip", number=1, edl=edl.model_dump(), edl_hash=edl_hash(edl))
        )

    clip = client.get("/api/v1/clips/clip").json()
    assert clip["revision"] == 1 and clip["preview"]["cues"]
    deleted = [w["index"] for w in clip["edl"]["words"] if w["deleted"]]
    state = {"deleted": deleted, "hook_text": "Hook", "cta_text": "CTA"}

    same = client.put("/api/v1/clips/clip/edit", json=state).json()
    assert same["revision"] == 1  # nothing changed: no new revision

    edited = client.put("/api/v1/clips/clip/edit", json={**state, "deleted": [*deleted, 30, 31]}).json()
    assert edited["revision"] == 2 and edited["duration"] < clip["duration"]

    everything = [w["index"] for w in clip["edl"]["words"]]
    assert client.put("/api/v1/clips/clip/edit", json={**state, "deleted": everything}).status_code == 422

    restored = client.post("/api/v1/clips/clip/revisions/1/restore").json()
    assert restored["revision"] == 3 and restored["duration"] == clip["duration"]
    assert client.post("/api/v1/clips/clip/revisions/9/restore").status_code == 404


def test_database_url_from_hosting_platforms_is_normalised() -> None:
    from clipforge_platform.settings import Settings

    assert (
        Settings(database_url="postgres://u:p@h:5432/d").database_url == "postgresql+psycopg://u:p@h:5432/d"
    )
    assert Settings(database_url="postgresql://u:p@h/d").database_url == "postgresql+psycopg://u:p@h/d"
    assert Settings(database_url="sqlite:///x.db").database_url == "sqlite:///x.db"


def test_batch_clips_and_renders(client: TestClient, env: list[tuple[str, str]]) -> None:
    from clipforge_platform.db import session_scope
    from clipforge_platform.models import Candidate, Video

    with session_scope() as session:
        session.add(Video(id="vid", source_kind="local", source_url="x"))
        for i, state in enumerate(["accepted", "accepted", "new", "rejected"]):
            session.add(
                Candidate(
                    id=f"c{i}", video_id="vid", start_line=i, end_line=i, first_word=0, last_word=1,
                    start=0.0, end=20.0, title=f"t{i}", status=state,
                )
            )  # fmt: skip

    created = client.post("/api/v1/videos/vid/clips").json()
    assert sorted(c["candidate"]["id"] for c in created) == ["c0", "c1"]
    assert [step for _, step in env] == ["edit", "edit"]
    assert client.post("/api/v1/videos/vid/clips").json() == []  # idempotent
    assert len(client.get("/api/v1/clips?video_id=vid").json()) == 2

    # No clip has an edit yet, so there is nothing to render.
    client.post("/api/v1/videos/vid/renders")
    assert [step for _, step in env] == ["edit", "edit"]
