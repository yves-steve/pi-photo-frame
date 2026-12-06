"""Tests for EXIF auto-orientation, fit modes, and QR onboarding image rendering."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from pi_photo_frame.imaging import (
    make_qr_png_bytes,
    prepare_photo_image,
    render_onboarding_image,
)


def test_prepare_photo_image_fit_modes_and_rotation(tmp_path: Path) -> None:
    # Generate a solid red portrait test image.
    src = tmp_path / "portrait.jpg"
    Image.new("RGB", (600, 1200), (200, 40, 40)).save(src, format="JPEG")

    # Verify all framing modes output exact target dimensions in RGB.
    for mode in ("blur", "contain", "cover"):
        out = prepare_photo_image(src, (640, 360), fit_mode=mode)
        assert out.size == (640, 360)
        assert out.mode == "RGB"

    # In contain mode, left pillarbox border should be pure black.
    contained = prepare_photo_image(src, (640, 360), fit_mode="contain")
    assert contained.getpixel((0, 180)) == (0, 0, 0)

    # In blur mode, left border should be a dimmed reddish blur (not pure black).
    blurred = prepare_photo_image(src, (640, 360), fit_mode="blur")
    r, g, b = blurred.getpixel((5, 180))
    assert r > 30 and r > g and r > b

    # 90-degree rotation preserves target framebuffer size.
    rotated = prepare_photo_image(src, (720, 1280), fit_mode="contain", rotation=90)
    assert rotated.size == (720, 1280)


def test_prepare_photo_image_applies_exif_orientation(tmp_path: Path) -> None:
    # Create a 400x200 image with EXIF Orientation=6 (rotate 90 CW -> portrait 200x400)
    # where the left half is red and right half is blue.
    img = Image.new("RGB", (400, 200), (255, 0, 0))
    for x in range(200, 400):
        for y in range(200):
            img.putpixel((x, y), (0, 0, 255))

    exif = img.getexif()
    exif[274] = 6  # Orientation tag: Rotate 90 CW
    src = tmp_path / "exif_rotated.jpg"
    img.save(src, format="JPEG", exif=exif)

    out = prepare_photo_image(src, (400, 400), fit_mode="contain")
    # After 90 CW rotation, the red left half becomes the TOP half, blue becomes BOTTOM.
    top_r, _top_g, top_b = out.getpixel((200, 50))
    bot_r, _bot_g, bot_b = out.getpixel((200, 350))
    assert top_r > 200 and top_b < 50
    assert bot_b > 200 and bot_r < 50


def test_render_onboarding_and_qr_bytes() -> None:
    # Verify onboarding screen dimensions/mode and raw PNG QR output.
    img = render_onboarding_image(
        (800, 480),
        web_url="http://192.168.1.42:8080",
        status_lines=["USB root: /media/photoframe"],
    )
    assert img.size == (800, 480)
    assert img.mode == "RGB"

    png = make_qr_png_bytes("https://photos.google.com/picker/test")
    assert png.startswith(b"\x89PNG")
