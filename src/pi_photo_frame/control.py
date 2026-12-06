"""Lightweight file-based IPC between the web UI and the slideshow process.

Uses atomic JSON file writes in `state_dir` so the web server and slideshow
process can exchange status snapshots, runtime setting overrides, and one-shot
navigation/rescan commands without a database or socket server.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


# --- Shared IPC data structures ---

@dataclass
class RuntimeOverrides:
    interval_seconds: float | None = None
    fit_mode: str | None = None
    paused: bool = False
    enable_usb: bool | None = None
    enable_local: bool | None = None
    enable_google_photos: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RuntimeOverrides":
        return cls(
            interval_seconds=data.get("interval_seconds"),
            fit_mode=data.get("fit_mode"),
            paused=bool(data.get("paused", False)),
            enable_usb=data.get("enable_usb"),
            enable_local=data.get("enable_local"),
            enable_google_photos=data.get("enable_google_photos"),
        )


@dataclass
class FrameStatus:
    updated_at: float = 0.0
    total_photos: int = 0
    counts_by_source: dict[str, int] = field(
        default_factory=lambda: {"usb": 0, "local": 0, "google_photos": 0}
    )
    usb_volumes: list[str] = field(default_factory=list)
    current_photo: str | None = None
    current_source: str | None = None
    paused: bool = False
    sleeping: bool = False
    interval_seconds: float = 15.0
    fit_mode: str = "blur"


# --- Atomic JSON I/O helpers ---

def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    # Write to a PID-scoped temp file and rename atomically to avoid partial reads.
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + f".tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    os.replace(tmp, target)


def _read_json(target: Path) -> dict[str, Any]:
    if not target.exists():
        return {}
    try:
        with target.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


# --- Control bridge ---

class ControlBridge:
    """Stores commands, runtime overrides, and live slideshow status in JSON files."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.status_file = state_dir / "status.json"
        self.overrides_file = state_dir / "overrides.json"
        self.command_file = state_dir / "command.json"

    def write_status(self, status: FrameStatus) -> None:
        # Publish current slideshow state with a fresh timestamp.
        payload = asdict(status)
        payload["updated_at"] = time.time()
        _atomic_write_json(self.status_file, payload)

    def read_status(self) -> FrameStatus:
        # Read the latest published slideshow status, returning defaults if absent.
        raw = _read_json(self.status_file)
        if not raw:
            return FrameStatus()
        return FrameStatus(
            updated_at=float(raw.get("updated_at", 0.0)),
            total_photos=int(raw.get("total_photos", 0)),
            counts_by_source=dict(
                raw.get("counts_by_source", {"usb": 0, "local": 0, "google_photos": 0})
            ),
            usb_volumes=list(raw.get("usb_volumes", [])),
            current_photo=raw.get("current_photo"),
            current_source=raw.get("current_source"),
            paused=bool(raw.get("paused", False)),
            sleeping=bool(raw.get("sleeping", False)),
            interval_seconds=float(raw.get("interval_seconds", 15.0)),
            fit_mode=str(raw.get("fit_mode", "blur")),
        )

    def read_overrides(self) -> RuntimeOverrides:
        # Load web UI overrides applied on top of config.yaml.
        return RuntimeOverrides.from_dict(_read_json(self.overrides_file))

    def save_overrides(self, overrides: RuntimeOverrides) -> None:
        # Persist web UI overrides atomically.
        _atomic_write_json(self.overrides_file, overrides.to_dict())

    def send_command(self, action: str) -> None:
        """Queue a one-shot action ('next', 'prev', 'reshuffle', 'rescan')."""
        _atomic_write_json(
            self.command_file,
            {"action": action, "timestamp": time.time()},
        )

    def consume_command(self) -> str | None:
        """Read and remove any pending command."""
        if not self.command_file.exists():
            return None
        data = _read_json(self.command_file)
        try:
            self.command_file.unlink(missing_ok=True)
        except OSError:
            pass
        action = data.get("action")
        return str(action) if action else None
