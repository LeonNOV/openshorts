"""HTTP tests for the too-short-source gate on /api/process.

A 24s Short cannot yield 15-60s clips: the model returns nothing and the job
dies with "no usable clips" after burning managed minutes (prod 20-ago). The
gate rejects such sources at submit on the local ingest paths, with the
duration probe stubbed at its seam (_media_duration_seconds). URL sources are
a blanket 400 now - the link download feature is removed. Probe failures
(duration 0) fail open — the job starts normally.
"""

import asyncio
import os

import httpx
import pytest

app_module = pytest.importorskip("app")


def _post_process(json_body=None, files=None, data=None):
    async def _do():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://testserver") as client:
            return await client.post(
                "/api/process", json=json_body, files=files, data=data,
                headers={"X-Gemini-Key": "test-key"},
            )
    return asyncio.run(_do())


@pytest.fixture()
def dirs(tmp_path, monkeypatch):
    out_root = tmp_path / "output"
    up_root = tmp_path / "uploads"
    out_root.mkdir()
    up_root.mkdir()
    monkeypatch.setattr(app_module, "OUTPUT_DIR", str(out_root))
    monkeypatch.setattr(app_module, "UPLOAD_DIR", str(up_root))
    return out_root, up_root


def test_source_url_is_refused(dirs):
    resp = _post_process({"url": "https://www.youtube.com/watch?v=short",
                          "acknowledged": True})
    assert resp.status_code == 403
    assert "已移除链接" in resp.json()["detail"]


def test_source_url_is_refused_even_with_force_low_quality(dirs):
    # The flag is a no-op leftover; the URL is refused either way.
    resp = _post_process({"url": "https://www.youtube.com/watch?v=short",
                          "acknowledged": True, "force_low_quality": True})
    assert resp.status_code == 403


def test_short_upload_is_rejected_and_cleaned_up(dirs, monkeypatch):
    out_root, up_root = dirs
    monkeypatch.setattr(app_module, "_media_duration_seconds", lambda path: 24.0)
    resp = _post_process(files={"file": ("short.mp4", b"fake-bytes", "video/mp4")},
                         data={"acknowledged": "true"})
    assert resp.status_code == 400
    assert "24s" in resp.json()["detail"]
    # The rejected upload and its job dir must not linger on disk.
    assert os.listdir(up_root) == []
    assert os.listdir(out_root) == []


def test_short_thumbnail_session_is_rejected(dirs, monkeypatch):
    out_root, up_root = dirs
    video = up_root / "thumb_sess1_source.mp4"
    video.write_bytes(b"fake-video-bytes")
    monkeypatch.setitem(app_module.thumbnail_sessions, "sess1", {
        "user_id": None, "video_path": str(video),
        "transcript_ready": False, "transcript": None,
    })
    monkeypatch.setattr(app_module, "_media_duration_seconds", lambda path: 24.0)
    resp = _post_process({"thumbnail_session_id": "sess1", "acknowledged": True})
    assert resp.status_code == 400
    # The session's own video stays; only the aborted job dir is cleaned.
    assert os.path.exists(video)
    assert os.listdir(out_root) == []
