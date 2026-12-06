"""Configuration loading and data models for pi-photo-frame.

Defines typed dataclasses for display, photo sources, Google Photos OAuth/download
limits, web server settings, and runtime state, and parses YAML config files with
validation and safe defaults.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# Fallback locations checked when no explicit config path or env var is given.
DEFAULT_CONFIG_PATHS = (
    Path("/etc/pi-photo-frame/config.yaml"),
    Path("config.yaml"),
)


# --- Configuration data models ---

@dataclass
class DisplayConfig:
    interval_seconds: float = 15.0
    fade_seconds: float = 0.8
    fit_mode: str = "blur"  # "blur", "contain", or "cover"
    rotation: int = 0  # 0, 90, 180, 270
    active_start: str | None = "07:00"
    active_end: str | None = "23:00"
    max_width: int = 1920
    max_height: int = 1080
    show_clock: bool = False


@dataclass
class SourcesConfig:
    usb_mount_root: Path = Path("/media/photoframe")
    extra_usb_mount_roots: list[Path] = field(default_factory=list)
    auto_detect_desktop_mounts: bool = True
    local_dir: Path = Path("/var/lib/pi-photo-frame/local")
    google_photos_dir: Path = Path("/var/lib/pi-photo-frame/google-photos")
    enable_usb: bool = True
    enable_local: bool = True
    enable_google_photos: bool = True
    rescan_interval_seconds: float = 5.0


@dataclass
class GooglePhotosConfig:
    client_secrets_file: Path = Path("/etc/pi-photo-frame/client_secret.json")
    token_file: Path = Path("/var/lib/pi-photo-frame/google_token.json")
    download_max_width: int = 1920
    download_max_height: int = 1080


@dataclass
class WebConfig:
    host: str = "0.0.0.0"
    port: int = 8080


@dataclass
class RuntimeConfig:
    state_dir: Path = Path("/var/lib/pi-photo-frame/state")


@dataclass
class AppConfig:
    display: DisplayConfig = field(default_factory=DisplayConfig)
    sources: SourcesConfig = field(default_factory=SourcesConfig)
    google_photos: GooglePhotosConfig = field(default_factory=GooglePhotosConfig)
    web: WebConfig = field(default_factory=WebConfig)
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)
    config_path: Path | None = None

    def ensure_directories(self) -> None:
        """Create writable local directories if they do not exist."""
        for directory in (
            self.sources.local_dir,
            self.sources.google_photos_dir,
            self.runtime.state_dir,
            self.google_photos.token_file.parent,
        ):
            directory.mkdir(parents=True, exist_ok=True)


# --- Validation & path resolution helpers ---

def _as_path(value: Any, default: Path) -> Path:
    if value is None or value == "":
        return default
    return Path(os.path.expanduser(str(value)))


def _validate_fit_mode(mode: str) -> str:
    normalized = mode.strip().lower()
    if normalized not in {"blur", "contain", "cover"}:
        raise ValueError(f"Unsupported fit_mode '{mode}'. Use 'blur', 'contain', or 'cover'.")
    return normalized


def _validate_rotation(rotation: int) -> int:
    if rotation not in {0, 90, 180, 270}:
        raise ValueError(f"Unsupported rotation '{rotation}'. Use 0, 90, 180, or 270.")
    return rotation


def resolve_config_path(explicit_path: str | Path | None = None) -> Path | None:
    """Resolve configuration file from explicit flag, env var, or default locations."""
    if explicit_path:
        return Path(explicit_path)
    env_path = os.environ.get("PI_PHOTO_FRAME_CONFIG")
    if env_path:
        return Path(env_path)
    for candidate in DEFAULT_CONFIG_PATHS:
        if candidate.exists():
            return candidate
    return None


# --- YAML loader ---

def load_config(path: str | Path | None = None) -> AppConfig:
    """Load application configuration from YAML, falling back to safe defaults."""
    # Read raw YAML sections if a config file exists on disk.
    resolved = resolve_config_path(path)
    raw: dict[str, Any] = {}
    if resolved and resolved.exists():
        with resolved.open("r", encoding="utf-8") as fh:
            loaded = yaml.safe_load(fh)
            if isinstance(loaded, dict):
                raw = loaded

    disp_raw = raw.get("display", {}) or {}
    src_raw = raw.get("sources", {}) or {}
    gp_raw = raw.get("google_photos", {}) or {}
    web_raw = raw.get("web", {}) or {}
    rt_raw = raw.get("runtime", {}) or {}

    # Parse and clamp display timing, framing, rotation, and active schedule.
    display = DisplayConfig(
        interval_seconds=max(2.0, float(disp_raw.get("interval_seconds", 15.0))),
        fade_seconds=max(0.0, float(disp_raw.get("fade_seconds", 0.8))),
        fit_mode=_validate_fit_mode(str(disp_raw.get("fit_mode", "blur"))),
        rotation=_validate_rotation(int(disp_raw.get("rotation", 0))),
        active_start=disp_raw.get("active_start", "07:00") or None,
        active_end=disp_raw.get("active_end", "23:00") or None,
        max_width=max(320, int(disp_raw.get("max_width", 1920))),
        max_height=max(240, int(disp_raw.get("max_height", 1080))),
        show_clock=bool(disp_raw.get("show_clock", False)),
    )

    # Parse photo source directories and USB mount root overrides.
    extra_roots_raw = src_raw.get("extra_usb_mount_roots") or []
    extra_roots = [
        _as_path(entry, Path("/media/photoframe"))
        for entry in extra_roots_raw
        if entry
    ]

    sources = SourcesConfig(
        usb_mount_root=_as_path(src_raw.get("usb_mount_root"), Path("/media/photoframe")),
        extra_usb_mount_roots=extra_roots,
        auto_detect_desktop_mounts=bool(src_raw.get("auto_detect_desktop_mounts", True)),
        local_dir=_as_path(src_raw.get("local_dir"), Path("/var/lib/pi-photo-frame/local")),
        google_photos_dir=_as_path(
            src_raw.get("google_photos_dir"), Path("/var/lib/pi-photo-frame/google-photos")
        ),
        enable_usb=bool(src_raw.get("enable_usb", True)),
        enable_local=bool(src_raw.get("enable_local", True)),
        enable_google_photos=bool(src_raw.get("enable_google_photos", True)),
        rescan_interval_seconds=max(1.0, float(src_raw.get("rescan_interval_seconds", 5.0))),
    )

    # Parse Google Photos OAuth paths and download resolution caps.
    google_photos = GooglePhotosConfig(
        client_secrets_file=_as_path(
            gp_raw.get("client_secrets_file"), Path("/etc/pi-photo-frame/client_secret.json")
        ),
        token_file=_as_path(
            gp_raw.get("token_file"), Path("/var/lib/pi-photo-frame/google_token.json")
        ),
        download_max_width=max(320, int(gp_raw.get("download_max_width", 1920))),
        download_max_height=max(240, int(gp_raw.get("download_max_height", 1080))),
    )

    # Parse web server bind host/port and runtime IPC state directory.
    web = WebConfig(
        host=str(web_raw.get("host", "0.0.0.0")),
        port=int(web_raw.get("port", 8080)),
    )

    runtime = RuntimeConfig(
        state_dir=_as_path(rt_raw.get("state_dir"), Path("/var/lib/pi-photo-frame/state")),
    )

    return AppConfig(
        display=display,
        sources=sources,
        google_photos=google_photos,
        web=web,
        runtime=runtime,
        config_path=resolved,
    )
