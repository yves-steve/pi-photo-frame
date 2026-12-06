"""Tests for unified USB / SD / Google Photos source scanning and shuffle playlist."""

from __future__ import annotations

import random
from pathlib import Path

from pi_photo_frame.config import SourcesConfig
from pi_photo_frame.sources import PhotoItem, ShufflePlaylist, scan_sources


def _touch(path: Path) -> Path:
    # Helper to create a dummy image file on disk.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fake-image-bytes")
    return path


def test_scan_sources_combines_usb_local_and_google_photos(tmp_path: Path) -> None:
    usb_root = tmp_path / "usb"
    local_dir = tmp_path / "local"
    gp_dir = tmp_path / "gp"

    # Populate USB volumes, including OS metadata files that must be skipped.
    _touch(usb_root / "VACATION_USB" / "beach.jpg")
    _touch(usb_root / "VACATION_USB" / "nested" / "sunset.PNG")
    # OS metadata junk that must be ignored
    _touch(usb_root / "VACATION_USB" / "._beach.jpg")
    _touch(usb_root / "VACATION_USB" / "System Volume Information" / "ignore.jpg")
    _touch(usb_root / "SD_CARD_READER" / "DCIM" / "IMG_001.jpeg")

    # Populate local SD and Google Photos cache directories (plus a non-image file).
    _touch(local_dir / "family.webp")
    _touch(gp_dir / "gp_123_mountain.jpg")
    _touch(gp_dir / "notes.txt")

    cfg = SourcesConfig(
        usb_mount_root=usb_root,
        local_dir=local_dir,
        google_photos_dir=gp_dir,
    )
    snap = scan_sources(cfg)

    assert snap.counts_by_source == {"usb": 3, "local": 1, "google_photos": 1}
    assert snap.usb_volumes == ["SD_CARD_READER", "VACATION_USB"]
    assert len(snap.photos) == 5


def test_scan_sources_includes_extra_usb_mount_roots(tmp_path: Path) -> None:
    # Verify extra_usb_mount_roots are scanned even when desktop auto-detection is off.
    usb_root = tmp_path / "photoframe"
    desktop_root = tmp_path / "media_user"
    _touch(desktop_root / "photos" / "ssd_pic.jpg")

    cfg = SourcesConfig(
        usb_mount_root=usb_root,
        extra_usb_mount_roots=[desktop_root],
        auto_detect_desktop_mounts=False,
        local_dir=tmp_path / "local",
        google_photos_dir=tmp_path / "gp",
    )
    snap = scan_sources(cfg)
    assert snap.counts_by_source["usb"] == 1
    assert snap.usb_volumes == ["photos"]


def test_scan_sources_respects_source_toggles(tmp_path: Path) -> None:
    # Verify per-source enable flags filter out disabled sources.
    usb_root = tmp_path / "usb"
    local_dir = tmp_path / "local"
    gp_dir = tmp_path / "gp"
    _touch(usb_root / "STICK" / "a.jpg")
    _touch(local_dir / "b.jpg")
    _touch(gp_dir / "c.jpg")

    cfg = SourcesConfig(
        usb_mount_root=usb_root,
        local_dir=local_dir,
        google_photos_dir=gp_dir,
    )
    snap = scan_sources(cfg, enable_usb=False, enable_local=True, enable_google_photos=False)
    assert snap.counts_by_source == {"usb": 0, "local": 1, "google_photos": 0}
    assert [p.path.name for p in snap.photos] == ["b.jpg"]


def test_shuffle_playlist_shows_every_photo_once_per_cycle() -> None:
    # Verify a full cycle visits every item once before repeating.
    items = [PhotoItem(Path(f"/img/{i}.jpg"), "local", "Local") for i in range(6)]
    playlist = ShufflePlaylist(rng=random.Random(42))
    assert playlist.sync(items) is True

    first_cycle = [playlist.next_photo() for _ in range(6)]
    assert len({p.key for p in first_cycle if p}) == 6

    # Next cycle should also cover all 6 and avoid immediate back-to-back repeat.
    first_of_second = playlist.next_photo()
    assert first_of_second is not None
    assert first_of_second.key != first_cycle[-1].key


def test_shuffle_playlist_handles_usb_hotplug_and_unplug() -> None:
    local_items = [PhotoItem(Path("/local/a.jpg"), "local", "Local")]
    usb_items = [
        PhotoItem(Path("/usb/1.jpg"), "usb", "STICK"),
        PhotoItem(Path("/usb/2.jpg"), "usb", "STICK"),
    ]
    playlist = ShufflePlaylist(rng=random.Random(7))
    playlist.sync(local_items)
    assert playlist.next_photo() == local_items[0]

    # USB drive plugged in: newly added photos are mixed into the queue.
    assert playlist.sync(local_items + usb_items) is True
    assert playlist.total_count == 3

    seen = {playlist.next_photo().key, playlist.next_photo().key}
    assert seen == {usb_items[0].key, usb_items[1].key}

    # USB drive unplugged: removed photos are pruned cleanly.
    assert playlist.sync(local_items) is True
    assert playlist.total_count == 1
    assert playlist.next_photo() == local_items[0]


def test_shuffle_playlist_previous_photo_history() -> None:
    # Verify previous_photo steps back and re-queues the current photo.
    items = [PhotoItem(Path(f"/img/{i}.jpg"), "local", "Local") for i in range(3)]
    playlist = ShufflePlaylist(rng=random.Random(1))
    playlist.sync(items)

    first = playlist.next_photo()
    second = playlist.next_photo()
    assert first != second
    assert playlist.previous_photo() == first
    assert playlist.next_photo() == second
