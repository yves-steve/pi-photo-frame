"""Tests for GitHub release update checking, version comparison, and atomic cache writes."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from unittest.mock import patch

from pi_photo_frame import __version__
from pi_photo_frame.updater import (
    CACHE_NAME,
    check_latest_release,
    is_newer,
    parse_version,
    read_cached_update,
)


def test_version_comparison() -> None:
    # Verify semver parsing, multi-digit components, equal versions, and invalid tags.
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert is_newer("v0.10.0", "0.9.0")
    assert not is_newer("v0.1.0", "0.1.0")
    assert not is_newer("garbage", "0.1.0")


def test_read_cached_update_refreshes_current_version(tmp_path: Path) -> None:
    # Write a stale cached current version and verify read_cached_update re-evaluates it.
    (tmp_path / CACHE_NAME).write_text(
        json.dumps(
            {
                "current": "0.0.1",
                "latest": "v9.9.9",
                "url": "https://github.com/yves-steve/pi-photo-frame/releases/tag/v9.9.9",
                "available": True,
                "checked_at": 1234.0,
            }
        ),
        encoding="utf-8",
    )
    info = read_cached_update(tmp_path)
    assert info is not None
    assert info.current == __version__
    assert info.latest == "v9.9.9"
    assert info.available is True


def test_check_latest_release_concurrent_writes_leave_clean_cache(tmp_path: Path) -> None:
    # Stub GitHub API responses and hammer check_latest_release from two threads.
    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, str]:
            return {
                "tag_name": "v9.9.9",
                "html_url": "https://github.com/yves-steve/pi-photo-frame/releases/tag/v9.9.9",
            }

    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def _worker() -> None:
        try:
            barrier.wait()
            for _ in range(5):
                check_latest_release(tmp_path)
        except Exception as exc:
            errors.append(exc)

    with patch("pi_photo_frame.updater.requests.get", return_value=_FakeResp()):
        t1 = threading.Thread(target=_worker)
        t2 = threading.Thread(target=_worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

    # Confirm no errors and no leftover temp files in state_dir.
    assert errors == []
    assert [p.name for p in tmp_path.iterdir()] == [CACHE_NAME]
    cached = read_cached_update(tmp_path)
    assert cached is not None
    assert cached.latest == "v9.9.9"
