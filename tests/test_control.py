"""Tests for ControlBridge IPC and active-hours schedule logic."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from pi_photo_frame.control import ControlBridge, FrameStatus, RuntimeOverrides
from pi_photo_frame.display import is_within_active_hours


def test_control_bridge_roundtrip(tmp_path: Path) -> None:
    bridge = ControlBridge(tmp_path)

    # Verify status publish and read-back.
    bridge.write_status(
        FrameStatus(
            total_photos=12,
            counts_by_source={"usb": 5, "local": 2, "google_photos": 5},
            usb_volumes=["MY_USB"],
            current_photo="beach.jpg",
            current_source="MY_USB",
            paused=False,
        )
    )
    status = bridge.read_status()
    assert status.total_photos == 12
    assert status.current_photo == "beach.jpg"
    assert status.usb_volumes == ["MY_USB"]

    # Verify runtime overrides persist across reads.
    bridge.save_overrides(RuntimeOverrides(interval_seconds=20.0, fit_mode="cover", paused=True))
    overrides = bridge.read_overrides()
    assert overrides.interval_seconds == 20.0
    assert overrides.fit_mode == "cover"
    assert overrides.paused is True

    # Verify one-shot commands are consumed once and then cleared.
    bridge.send_command("reshuffle")
    assert bridge.consume_command() == "reshuffle"
    assert bridge.consume_command() is None


def test_active_hours_window() -> None:
    # Standard daytime window (07:00 -> 23:00) and disabled schedule (None, None).
    assert is_within_active_hours("07:00", "23:00", dt.datetime(2026, 12, 5, 14, 0)) is True
    assert is_within_active_hours("07:00", "23:00", dt.datetime(2026, 12, 5, 23, 30)) is False
    assert is_within_active_hours(None, None, dt.datetime(2026, 12, 5, 3, 0)) is True

    # Overnight active window (20:00 -> 08:00).
    assert is_within_active_hours("20:00", "08:00", dt.datetime(2026, 12, 5, 2, 0)) is True
    assert is_within_active_hours("20:00", "08:00", dt.datetime(2026, 12, 5, 12, 0)) is False
