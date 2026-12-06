"""Notify-only update check against the latest GitHub release.

Compares the running package version against the latest GitHub release tag,
caches the result in `state_dir/update.json`, and surfaces update notices in
the web UI without ever modifying or installing files automatically.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from . import __version__

logger = logging.getLogger(__name__)

REPO = "yves-steve/pi-photo-frame"
CACHE_NAME = "update.json"


# --- Update metadata & version comparison ---

@dataclass
class UpdateInfo:
    current: str
    latest: str
    url: str
    available: bool
    checked_at: float


def parse_version(raw: str) -> tuple[int, ...]:
    """Turn 'v1.2.3' (or '1.2.3-rc1') into (1, 2, 3); unparseable input gives ()."""
    match = re.match(r"^v?(\d+(?:\.\d+)*)", raw.strip())
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(latest: str, current: str) -> bool:
    latest_v, current_v = parse_version(latest), parse_version(current)
    return bool(latest_v) and latest_v > current_v


# --- GitHub release check & local cache ---

def check_latest_release(state_dir: Path, repo: str = REPO, timeout: float = 10.0) -> UpdateInfo:
    """Query GitHub for the latest release and cache the result in state_dir."""
    # Fetch latest release metadata from the GitHub REST API.
    resp = requests.get(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json"},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    latest = str(data.get("tag_name", ""))
    info = UpdateInfo(
        current=__version__,
        latest=latest,
        url=str(data.get("html_url", f"https://github.com/{repo}/releases")),
        available=is_newer(latest, __version__),
        checked_at=time.time(),
    )

    # Atomically persist the check result so the web UI can display it offline.
    state_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{CACHE_NAME}.", suffix=".tmp", dir=state_dir)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(info.__dict__, fh)
        os.replace(tmp_path, state_dir / CACHE_NAME)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return info


def read_cached_update(state_dir: Path) -> UpdateInfo | None:
    """Return the cached result only if it still describes a newer version than the running one."""
    try:
        data = json.loads((state_dir / CACHE_NAME).read_text(encoding="utf-8"))
        info = UpdateInfo(**data)
    except (OSError, ValueError, TypeError):
        return None
    # Re-evaluate against the running version in case the user already updated.
    info.current = __version__
    info.available = is_newer(info.latest, __version__)
    return info if info.available else None
