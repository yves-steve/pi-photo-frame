"""Tests for the Flask mobile control panel and Google Photos Picker routes."""

from __future__ import annotations

from pathlib import Path

from pi_photo_frame.config import (
    AppConfig,
    GooglePhotosConfig,
    RuntimeConfig,
    SourcesConfig,
)
from pi_photo_frame.control import ControlBridge
from pi_photo_frame.web import create_web_app


def test_web_ui_renders_and_handles_controls(tmp_path: Path) -> None:
    # Seed a local photo and build a test Flask client without Google credentials.
    local_dir = tmp_path / "local"
    local_dir.mkdir()
    (local_dir / "sample.jpg").write_bytes(b"img")

    cfg = AppConfig(
        sources=SourcesConfig(
            usb_mount_root=tmp_path / "usb",
            local_dir=local_dir,
            google_photos_dir=tmp_path / "gp",
        ),
        google_photos=GooglePhotosConfig(
            client_secrets_file=tmp_path / "missing_secret.json",
            token_file=tmp_path / "token.json",
        ),
        runtime=RuntimeConfig(state_dir=tmp_path / "state"),
    )

    app = create_web_app(cfg)
    client = app.test_client()

    # Verify dashboard HTML and JSON status endpoint.
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Raspberry Pi Photo Frame" in resp.data
    assert b"Credentials missing" in resp.data

    api = client.get("/api/status")
    assert api.status_code == 200
    assert api.get_json()["google_photos_authorized"] is False

    # Trigger next slide command via POST and verify ControlBridge receives it.
    act = client.post("/action/next")
    assert act.status_code == 302
    bridge = ControlBridge(cfg.runtime.state_dir)
    assert bridge.consume_command() == "next"

    # Update settings via form and verify overrides are persisted.
    upd = client.post(
        "/settings",
        data={
            "enable_usb": "on",
            "interval_seconds": "25",
            "fit_mode": "contain",
        },
    )
    assert upd.status_code == 302
    overrides = bridge.read_overrides()
    assert overrides.enable_usb is True
    assert overrides.enable_local is False
    assert overrides.interval_seconds == 25.0
    assert overrides.fit_mode == "contain"


def _make_app(tmp_path: Path):
    # Helper to construct an isolated Flask app + AppConfig rooted in tmp_path.
    cfg = AppConfig(
        sources=SourcesConfig(
            usb_mount_root=tmp_path / "usb",
            local_dir=tmp_path / "local",
            google_photos_dir=tmp_path / "gp",
        ),
        google_photos=GooglePhotosConfig(
            client_secrets_file=tmp_path / "missing_secret.json",
            token_file=tmp_path / "token.json",
        ),
        runtime=RuntimeConfig(state_dir=tmp_path / "state"),
    )
    return create_web_app(cfg), cfg


def test_cross_site_post_is_rejected(tmp_path: Path) -> None:
    client = _make_app(tmp_path)[0].test_client()
    # Different host
    assert client.post("/action/next", headers={"Origin": "http://evil.example"}).status_code == 403
    # Same origin (including normalized default port)
    assert client.post("/action/next", headers={"Origin": "http://localhost"}).status_code == 302
    assert client.post("/action/next", headers={"Origin": "http://localhost:80"}).status_code == 302
    # Different port on same host
    assert client.post("/action/next", headers={"Origin": "http://localhost:8080"}).status_code == 403
    # Scheme mismatch on same hostname (HTTP origin posting to HTTPS endpoint)
    assert (
        client.post(
            "/action/next",
            base_url="https://photoframe.local",
            headers={"Origin": "http://photoframe.local"},
        ).status_code
        == 403
    )
    # Matching HTTPS origin with explicit default port 443
    assert (
        client.post(
            "/action/next",
            base_url="https://photoframe.local",
            headers={"Origin": "https://photoframe.local:443"},
        ).status_code
        == 302
    )
    # Sandboxed/null Origin rejected
    assert client.post("/action/next", headers={"Origin": "null"}).status_code == 403
    # Non-browser requests without Origin/Referer still allowed
    assert client.post("/action/next").status_code == 302


def test_update_banner_shown_when_newer_release_cached(tmp_path: Path) -> None:
    # Seed a cached update.json and verify the dashboard renders the update banner.
    import json

    app, cfg = _make_app(tmp_path)
    cfg.runtime.state_dir.mkdir(parents=True, exist_ok=True)
    (cfg.runtime.state_dir / "update.json").write_text(
        json.dumps(
            {"current": "0.1.0", "latest": "v9.9.9", "url": "https://x", "available": True, "checked_at": 0}
        )
    )
    assert b"Update available" in app.test_client().get("/").data
