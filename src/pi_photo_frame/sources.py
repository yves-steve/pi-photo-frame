"""Unified photo source discovery (USB drives, memory cards, Google Photos) and shuffle bag.

Scans configured USB mount roots, the local SD card directory, and the cached
Google Photos directory, ignoring OS metadata/sidecar files, and maintains a
non-repeating shuffle playlist that adapts cleanly to hot-plugged drives.
"""

from __future__ import annotations

import getpass
import os
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .config import SourcesConfig

# File extensions and OS metadata folder names recognized/skipped during scans.
SUPPORTED_EXTENSIONS = frozenset({
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".gif",
    ".heic",
    ".heif",
})

IGNORED_DIR_NAMES = frozenset({
    "system volume information",
    "$recycle.bin",
    ".spotlight-v100",
    ".trashes",
    ".fseventsd",
    "@eadir",
    "__macosx",
    "lost+found",
})


# --- Source snapshot models ---

@dataclass(frozen=True)
class PhotoItem:
    path: Path
    source: str  # "usb", "local", or "google_photos"
    volume: str  # USB mount name or source label

    @property
    def key(self) -> str:
        return str(self.path)


@dataclass
class SourceSnapshot:
    photos: list[PhotoItem]
    counts_by_source: dict[str, int]
    usb_volumes: list[str]


# --- Directory scanning & USB root discovery ---

def _is_supported_image(path: Path) -> bool:
    name = path.name
    if name.startswith(".") or name.startswith("._"):
        return False
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def _walk_images(root: Path, source: str, volume: str) -> list[PhotoItem]:
    # Recursively collect supported image files while pruning hidden/OS folders.
    if not root.exists() or not root.is_dir():
        return []
    found: list[PhotoItem] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # Prune hidden and OS metadata directories in-place.
        dirnames[:] = [
            d
            for d in dirnames
            if not d.startswith(".") and d.lower() not in IGNORED_DIR_NAMES
        ]
        base = Path(dirpath)
        for filename in filenames:
            candidate = base / filename
            if _is_supported_image(candidate):
                found.append(PhotoItem(path=candidate, source=source, volume=volume))
    found.sort(key=lambda item: str(item.path))
    return found


def _resolve_usb_roots(cfg: SourcesConfig) -> list[Path]:
    """Return all deduplicated directories where USB/removable drives may be mounted."""
    candidates: list[Path] = [cfg.usb_mount_root, *cfg.extra_usb_mount_roots]
    if cfg.auto_detect_desktop_mounts and os.name == "posix":
        try:
            user = getpass.getuser()
        except Exception:
            user = os.environ.get("USER", "")
        if user:
            candidates.append(Path("/media") / user)
            candidates.append(Path("/run/media") / user)

    seen: set[Path] = set()
    unique: list[Path] = []
    for root in candidates:
        resolved = root.resolve() if root.exists() else root
        if resolved not in seen:
            seen.add(resolved)
            unique.append(root)
    return unique


def scan_sources(
    cfg: SourcesConfig,
    *,
    enable_usb: bool | None = None,
    enable_local: bool | None = None,
    enable_google_photos: bool | None = None,
) -> SourceSnapshot:
    """Scan all enabled photo sources and return a consistent snapshot."""
    use_usb = cfg.enable_usb if enable_usb is None else enable_usb
    use_local = cfg.enable_local if enable_local is None else enable_local
    use_google = cfg.enable_google_photos if enable_google_photos is None else enable_google_photos

    photos: list[PhotoItem] = []
    counts = {"usb": 0, "local": 0, "google_photos": 0}
    usb_volumes: list[str] = []

    # Scan each mounted USB volume under all configured/detected USB roots.
    if use_usb:
        for usb_root in _resolve_usb_roots(cfg):
            if not usb_root.exists() or not usb_root.is_dir():
                continue
            try:
                children = sorted(usb_root.iterdir(), key=lambda p: p.name)
            except OSError:
                children = []
            for entry in children:
                if entry.is_dir() and not entry.name.startswith("."):
                    vol_photos = _walk_images(entry, source="usb", volume=entry.name)
                    if vol_photos:
                        if entry.name not in usb_volumes:
                            usb_volumes.append(entry.name)
                        photos.extend(vol_photos)
                        counts["usb"] += len(vol_photos)
                elif entry.is_file() and _is_supported_image(entry):
                    photos.append(PhotoItem(path=entry, source="usb", volume=usb_root.name))
                    counts["usb"] += 1

    # Scan the local SD card photo directory.
    if use_local:
        local_photos = _walk_images(cfg.local_dir, source="local", volume="SD Card / Local")
        photos.extend(local_photos)
        counts["local"] = len(local_photos)

    # Scan locally cached Google Photos imports.
    if use_google:
        gp_photos = _walk_images(
            cfg.google_photos_dir, source="google_photos", volume="Google Photos"
        )
        photos.extend(gp_photos)
        counts["google_photos"] = len(gp_photos)

    return SourceSnapshot(
        photos=photos,
        counts_by_source=counts,
        usb_volumes=usb_volumes,
    )


# --- Shuffle playlist ---

class ShufflePlaylist:
    """Non-repeating shuffle bag with history and hot-plug resilience.

    Every photo in the active library is shown once in random order before any
    photo repeats. When a USB drive is inserted or removed, new items are mixed
    into the remaining queue and missing items are pruned cleanly.
    """

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._items_by_key: dict[str, PhotoItem] = {}
        self._queue: list[str] = []
        self._history: list[str] = []
        self._current_key: str | None = None

    @property
    def total_count(self) -> int:
        return len(self._items_by_key)

    @property
    def current(self) -> PhotoItem | None:
        if self._current_key is None:
            return None
        return self._items_by_key.get(self._current_key)

    def sync(self, items: Iterable[PhotoItem]) -> bool:
        """Synchronize the playlist with a fresh source scan.

        Returns True if the set of available photos changed.
        """
        new_map = {item.key: item for item in items}
        old_keys = set(self._items_by_key.keys())
        new_keys = set(new_map.keys())
        if old_keys == new_keys:
            self._items_by_key = new_map
            return False

        removed = old_keys - new_keys
        added = list(new_keys - old_keys)

        self._items_by_key = new_map
        self._queue = [k for k in self._queue if k not in removed]
        self._history = [k for k in self._history if k not in removed]
        if self._current_key in removed:
            self._current_key = None

        if added:
            self._rng.shuffle(added)
            # Mix newly plugged-in or imported photos throughout the upcoming queue
            # so the user sees them promptly without waiting for an entire cycle.
            for key in added:
                insert_at = self._rng.randint(0, len(self._queue))
                self._queue.insert(insert_at, key)

        return True

    def reshuffle(self) -> None:
        """Rebuild and shuffle the queue from all currently available photos."""
        keys = list(self._items_by_key.keys())
        self._rng.shuffle(keys)
        # Avoid immediately repeating the currently displayed photo on reshuffle.
        if len(keys) > 1 and self._current_key is not None and keys[0] == self._current_key:
            keys.append(keys.pop(0))
        self._queue = keys

    def next_photo(self) -> PhotoItem | None:
        """Advance to the next shuffled photo (refilling the bag when empty)."""
        if not self._items_by_key:
            self._current_key = None
            return None

        if not self._queue:
            self.reshuffle()

        if self._current_key is not None and self._current_key in self._items_by_key:
            self._history.append(self._current_key)
            if len(self._history) > 100:
                self._history = self._history[-100:]

        while self._queue:
            next_key = self._queue.pop(0)
            if next_key in self._items_by_key:
                self._current_key = next_key
                return self._items_by_key[next_key]

        return None

    def previous_photo(self) -> PhotoItem | None:
        """Step back to the previously displayed photo, if available."""
        while self._history:
            prev_key = self._history.pop()
            if prev_key in self._items_by_key:
                if self._current_key is not None and self._current_key in self._items_by_key:
                    self._queue.insert(0, self._current_key)
                self._current_key = prev_key
                return self._items_by_key[prev_key]
        return self.current
