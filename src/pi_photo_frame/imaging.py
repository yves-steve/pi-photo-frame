"""Memory-safe image loading, EXIF orientation handling, and framing for Pi 3.

Handles decoding photos within tight RAM limits, applying EXIF orientation,
framing them with contain/cover/blurred-backdrop modes, rotating for mounted
displays, and generating onboarding/QR code graphics.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Tuple

import qrcode
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

# Register optional HEIC/HEIF support if pillow-heif is installed.
try:
    import pillow_heif  # type: ignore

    pillow_heif.register_heif_opener()
except Exception:
    # Optional dependency for HEIC/HEIF photos.
    pass

# Guard against decompression bombs while still permitting legitimate high-MP phone photos.
Image.MAX_IMAGE_PIXELS = 80_000_000


# --- Framing helpers ---

def _fit_contain(img: Image.Image, target_size: Tuple[int, int]) -> Image.Image:
    # Center the image on a black canvas without cropping.
    canvas = Image.new("RGB", target_size, (0, 0, 0))
    contained = ImageOps.contain(img, target_size, method=Image.Resampling.LANCZOS)
    x = (target_size[0] - contained.width) // 2
    y = (target_size[1] - contained.height) // 2
    canvas.paste(contained, (x, y))
    return canvas


def _fit_cover(img: Image.Image, target_size: Tuple[int, int]) -> Image.Image:
    # Scale and center-crop the image to completely fill target_size.
    return ImageOps.fit(img, target_size, method=Image.Resampling.LANCZOS)


def _fit_blur_backdrop(img: Image.Image, target_size: Tuple[int, int]) -> Image.Image:
    # Compute blur on a small downscaled copy first so the Raspberry Pi 3 CPU
    # handles it in a few milliseconds instead of seconds.
    tw, th = target_size
    small_w = max(64, tw // 8)
    small_h = max(64, th // 8)
    bg_small = ImageOps.fit(img, (small_w, small_h), method=Image.Resampling.BILINEAR)
    bg_small = bg_small.filter(ImageFilter.GaussianBlur(radius=6))
    bg_small = ImageEnhance.Brightness(bg_small).enhance(0.45)
    canvas = bg_small.resize(target_size, Image.Resampling.BILINEAR)

    # Paste the uncropped foreground photo centered over the dimmed blur backdrop.
    contained = ImageOps.contain(img, target_size, method=Image.Resampling.LANCZOS)
    x = (tw - contained.width) // 2
    y = (th - contained.height) // 2
    canvas.paste(contained, (x, y))
    return canvas


# --- Public image preparation & QR rendering ---

def prepare_photo_image(
    path: Path,
    target_size: Tuple[int, int],
    *,
    fit_mode: str = "blur",
    rotation: int = 0,
    max_decode_size: Tuple[int, int] | None = None,
) -> Image.Image:
    """Load, EXIF-orient, frame, and rotate a photo into an RGB PIL Image.

    Downscales aggressively during JPEG decode (`draft`) when possible to stay
    well within the Raspberry Pi 3's 1 GB RAM budget.
    """
    # Swap target dimensions before framing when the screen is rotated 90/270 degrees.
    tw, th = target_size
    if rotation in (90, 270):
        render_size = (th, tw)
    else:
        render_size = (tw, th)

    decode_cap = max_decode_size or (render_size[0] * 2, render_size[1] * 2)

    with Image.open(path) as raw:
        # Hint libjpeg to decode a smaller DCT size directly if available.
        try:
            raw.draft("RGB", decode_cap)
        except Exception:
            pass

        # Apply EXIF orientation tag and normalize to RGB.
        oriented = ImageOps.exif_transpose(raw)
        rgb = oriented.convert("RGB")

        # Cap huge images early before filtering or resizing.
        if rgb.width > decode_cap[0] or rgb.height > decode_cap[1]:
            rgb.thumbnail(decode_cap, Image.Resampling.BILINEAR)

        # Frame the image using the selected fit mode.
        if fit_mode == "contain":
            framed = _fit_contain(rgb, render_size)
        elif fit_mode == "cover":
            framed = _fit_cover(rgb, render_size)
        else:
            framed = _fit_blur_backdrop(rgb, render_size)

    # Apply display rotation after framing so the output matches screen orientation.
    if rotation:
        framed = framed.rotate(rotation, expand=True)
        if framed.size != target_size:
            framed = framed.resize(target_size, Image.Resampling.BILINEAR)

    return framed


def render_onboarding_image(
    target_size: Tuple[int, int],
    *,
    web_url: str,
    status_lines: list[str],
    rotation: int = 0,
) -> Image.Image:
    """Render a clean onboarding / QR screen when no photos are loaded yet."""
    tw, th = target_size
    render_size = (th, tw) if rotation in (90, 270) else (tw, th)
    rw, rh = render_size

    canvas = Image.new("RGB", render_size, (18, 22, 28))
    draw = ImageDraw.Draw(canvas)

    # Generate and center a QR code pointing to the Pi's web control panel.
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(web_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

    qr_dim = max(140, min(rw, rh) // 3)
    qr_img = qr_img.resize((qr_dim, qr_dim), Image.Resampling.NEAREST)

    qr_x = (rw - qr_dim) // 2
    qr_y = max(36, rh // 6)
    canvas.paste(qr_img, (qr_x, qr_y))

    # Draw centered instructions and source path hints beneath the QR code.
    font = ImageFont.load_default()
    lines = [
        "Raspberry Pi Photo Frame",
        "",
        "Plug in a USB drive / SD card reader with photos,",
        "or scan the QR code to import from Google Photos:",
        web_url,
        "",
        *status_lines,
    ]
    y = qr_y + qr_dim + 28
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        draw.text(((rw - text_w) // 2, y), line, fill=(230, 236, 245), font=font)
        y += max(18, text_h + 8)

    if rotation:
        canvas = canvas.rotate(rotation, expand=True)
    return canvas


def make_qr_png_bytes(data: str) -> bytes:
    """Generate PNG bytes for an inline QR code served by the web UI."""
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
