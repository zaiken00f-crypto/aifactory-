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
