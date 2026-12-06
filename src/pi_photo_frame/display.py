"""Lightweight Pygame slideshow renderer optimized for Raspberry Pi 3 (KMS/DRM).

Runs the fullscreen (or windowed preview) photo slideshow loop: handles
active-hours sleep schedules, keyboard/touch navigation, web UI commands,
periodic source rescans for USB hot-plugging, cross-fade transitions, and
optional clock overlays.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import platform
import signal
import socket
import time
from typing import Tuple

from PIL import Image

from .config import AppConfig
from .control import ControlBridge, FrameStatus, RuntimeOverrides
from .imaging import prepare_photo_image, render_onboarding_image
from .sources import PhotoItem, ShufflePlaylist, SourceSnapshot, scan_sources

logger = logging.getLogger(__name__)


# --- Network, schedule, and SDL environment helpers ---

def _detect_local_ip() -> str:
    # Probe outbound routing (no packets sent) to find the Pi's LAN IP for the QR screen.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "photoframe.local"


def _parse_hhmm(value: str | None) -> dt.time | None:
    if not value:
        return None
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        return dt.time(hour=int(parts[0]), minute=int(parts[1]))
    except ValueError:
        return None


def is_within_active_hours(
    active_start: str | None,
    active_end: str | None,
    now: dt.datetime | None = None,
) -> bool:
    """Return True if the frame should be awake right now."""
    start = _parse_hhmm(active_start)
    end = _parse_hhmm(active_end)
    if start is None or end is None:
        return True
    current = (now or dt.datetime.now()).time()
    if start <= end:
        return start <= current < end
    # Overnight window (e.g., 20:00 -> 08:00)
    return current >= start or current < end


def _configure_sdl_driver(windowed: bool) -> None:
    """Automatically choose KMS/DRM on headless Linux (Raspberry Pi OS Lite)."""
    if windowed:
        return
    if platform.system() == "Linux" and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
        os.environ.setdefault("SDL_FBDEV", "/dev/fb0")


def _pil_to_pygame_surface(pygame_mod, img: Image.Image):
    # Convert a PIL Image into a hardware-compatible RGB Pygame surface.
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    return pygame_mod.image.fromstring(rgb.tobytes(), rgb.size, "RGB").convert()


# --- Slideshow controller ---

class SlideshowApp:
    """Main fullscreen slideshow controller."""

    def __init__(self, config: AppConfig, *, windowed: bool = False) -> None:
        self.config = config
        self.windowed = windowed
        self.config.ensure_directories()
        self.bridge = ControlBridge(self.config.runtime.state_dir)
        self.playlist = ShufflePlaylist()
        self._running = True
        self._snapshot = SourceSnapshot(
            photos=[],
            counts_by_source={"usb": 0, "local": 0, "google_photos": 0},
            usb_volumes=[],
        )

    def stop(self, *_args) -> None:
        self._running = False

    def _effective_settings(self, overrides: RuntimeOverrides) -> Tuple[float, str, bool]:
        interval = (
            max(2.0, float(overrides.interval_seconds))
            if overrides.interval_seconds is not None
            else self.config.display.interval_seconds
        )
        fit_mode = (
            overrides.fit_mode
            if overrides.fit_mode in {"blur", "contain", "cover"}
            else self.config.display.fit_mode
        )
        return interval, fit_mode, overrides.paused

    def _rescan(self, overrides: RuntimeOverrides) -> bool:
        self._snapshot = scan_sources(
            self.config.sources,
            enable_usb=overrides.enable_usb,
            enable_local=overrides.enable_local,
            enable_google_photos=overrides.enable_google_photos,
        )
        return self.playlist.sync(self._snapshot.photos)

    def _publish_status(
        self,
        *,
        current_item: PhotoItem | None,
        overrides: RuntimeOverrides,
        sleeping: bool,
    ) -> None:
        interval, fit_mode, paused = self._effective_settings(overrides)
        self.bridge.write_status(
            FrameStatus(
                total_photos=self._snapshot.photos.__len__(),
                counts_by_source=self._snapshot.counts_by_source,
                usb_volumes=self._snapshot.usb_volumes,
                current_photo=current_item.path.name if current_item else None,
                current_source=current_item.volume if current_item else None,
                paused=paused,
                sleeping=sleeping,
                interval_seconds=interval,
                fit_mode=fit_mode,
            )
        )

    def _render_transition(
        self,
        pygame_mod,
        screen,
        old_surface,
        new_surface,
        fade_seconds: float,
    ) -> None:
        if old_surface is None or fade_seconds <= 0:
            screen.blit(new_surface, (0, 0))
            pygame_mod.display.flip()
            return

        start = time.monotonic()
        clock = pygame_mod.time.Clock()
        fading = new_surface.copy()
        while self._running:
            elapsed = time.monotonic() - start
            progress = min(1.0, elapsed / fade_seconds)
            alpha = int(progress * 255)
            screen.blit(old_surface, (0, 0))
            fading.set_alpha(alpha)
            screen.blit(fading, (0, 0))
            pygame_mod.display.flip()
            if progress >= 1.0:
                break
            pygame_mod.event.pump()
            clock.tick(30)

        screen.blit(new_surface, (0, 0))
        pygame_mod.display.flip()

    def _render_clock_overlay(self, pygame_mod, screen) -> None:
        if not self.config.display.show_clock:
            return
        font = pygame_mod.font.Font(None, 36)
        now_text = dt.datetime.now().strftime("%H:%M")
        text_surf = font.render(now_text, True, (240, 240, 240))
        pad = 12
        bg_rect = pygame_mod.Rect(
            screen.get_width() - text_surf.get_width() - pad * 3,
            screen.get_height() - text_surf.get_height() - pad * 2,
            text_surf.get_width() + pad * 2,
            text_surf.get_height() + pad,
        )
        overlay = pygame_mod.Surface((bg_rect.width, bg_rect.height), pygame_mod.SRCALPHA)
        overlay.fill((0, 0, 0, 120))
        screen.blit(overlay, bg_rect.topleft)
        screen.blit(text_surf, (bg_rect.x + pad, bg_rect.y + pad // 2))
        pygame_mod.display.flip()

    def run(self) -> None:
        # Initialize SDL/Pygame, register signal handlers, and open the display surface.
        _configure_sdl_driver(self.windowed)
        import pygame  # Deferred import so headless unit tests don't require SDL init.

        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)

        pygame.init()
        pygame.font.init()
        try:
            pygame.mouse.set_visible(self.windowed)
        except Exception:
            pass

        if self.windowed:
            target_size = (960, 540)
            screen = pygame.display.set_mode(target_size)
            pygame.display.set_caption("Pi Photo Frame (Preview)")
        else:
            screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            target_size = screen.get_size()

        logger.info("Slideshow started on %sx%s", target_size[0], target_size[1])

        # Perform initial source scan and initialize loop state.
        overrides = self.bridge.read_overrides()
        self._rescan(overrides)

        current_surface = None
        current_item: PhotoItem | None = None
        showing_onboarding = False
        last_slide_at = 0.0
        last_scan_at = time.monotonic()
        last_fit_mode = self.config.display.fit_mode
        clock = pygame.time.Clock()

        def show_item(item: PhotoItem | None, fit_mode: str, instant: bool = False) -> None:
            # Render either the QR onboarding screen (when empty) or a framed photo with fade.
            nonlocal current_surface, current_item, showing_onboarding, last_slide_at
            if item is None:
                ip = _detect_local_ip()
                web_url = f"http://{ip}:{self.config.web.port}"
                status_lines = [
                    f"USB root: {self.config.sources.usb_mount_root}",
                    f"Local folder: {self.config.sources.local_dir}",
                    f"Google Photos cache: {self.config.sources.google_photos_dir}",
                ]
                pil_img = render_onboarding_image(
                    target_size,
                    web_url=web_url,
                    status_lines=status_lines,
                    rotation=self.config.display.rotation,
                )
                surf = _pil_to_pygame_surface(pygame, pil_img)
                screen.blit(surf, (0, 0))
                pygame.display.flip()
                current_surface = surf
                current_item = None
                showing_onboarding = True
                last_slide_at = time.monotonic()
                return

            try:
                pil_img = prepare_photo_image(
                    item.path,
                    target_size,
                    fit_mode=fit_mode,
                    rotation=self.config.display.rotation,
                    max_decode_size=(
                        self.config.display.max_width,
                        self.config.display.max_height,
                    ),
                )
            except Exception as exc:
                logger.warning("Skipping unreadable image %s: %s", item.path, exc)
                return

            new_surface = _pil_to_pygame_surface(pygame, pil_img)
            fade = 0.0 if instant else self.config.display.fade_seconds
            self._render_transition(pygame, screen, current_surface, new_surface, fade)
            self._render_clock_overlay(pygame, screen)
            current_surface = new_surface
            current_item = item
            showing_onboarding = False
            last_slide_at = time.monotonic()

        try:
            while self._running:
                now_mono = time.monotonic()
                overrides = self.bridge.read_overrides()
                interval, fit_mode, paused = self._effective_settings(overrides)

                # Handle keyboard & touch/click events
                advance_action: str | None = None
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self._running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key in (pygame.K_ESCAPE, pygame.K_q):
                            self._running = False
                        elif event.key in (pygame.K_RIGHT, pygame.K_SPACE):
                            advance_action = "next"
                        elif event.key == pygame.K_LEFT:
                            advance_action = "prev"
                        elif event.key == pygame.K_p:
                            overrides.paused = not overrides.paused
                            self.bridge.save_overrides(overrides)
                            paused = overrides.paused
                        elif event.key == pygame.K_r:
                            advance_action = "reshuffle"
                    elif event.type == pygame.MOUSEBUTTONDOWN:
                        mx, _my = event.pos
                        if mx < target_size[0] * 0.3:
                            advance_action = "prev"
                        else:
                            advance_action = "next"
                    elif event.type == pygame.FINGERDOWN:
                        # Native Linux evdev touch events (e.g., 7" Touch Display 2 on kmsdrm).
                        # When rotated 90/270 degrees, tap position may map along x or y;
                        # use normalized x (or y when rotated 90/270) for Prev/Next.
                        coord = event.y if self.config.display.rotation in (90, 270) else event.x
                        if coord < 0.3:
                            advance_action = "prev"
                        else:
                            advance_action = "next"

                if not self._running:
                    break

                # Check web UI commands
                web_cmd = self.bridge.consume_command()
                if web_cmd:
                    advance_action = web_cmd

                # Night schedule / sleep mode
                awake = is_within_active_hours(
                    self.config.display.active_start,
                    self.config.display.active_end,
                )
                if not awake:
                    screen.fill((0, 0, 0))
                    pygame.display.flip()
                    current_surface = None
                    self._publish_status(
                        current_item=current_item, overrides=overrides, sleeping=True
                    )
                    time.sleep(2.0)
                    continue

                # Periodic source rescan (catches USB hot-plug / unplug & Google Photos imports)
                force_rescan = advance_action == "rescan"
                if force_rescan or (now_mono - last_scan_at >= self.config.sources.rescan_interval_seconds):
                    changed = self._rescan(overrides)
                    last_scan_at = now_mono
                    if changed:
                        logger.info(
                            "Photo library updated: %d total (%s)",
                            self.playlist.total_count,
                            self._snapshot.counts_by_source,
                        )
                        if self.playlist.total_count == 0:
                            show_item(None, fit_mode, instant=True)
                        elif showing_onboarding or (
                            current_item is not None and not current_item.path.exists()
                        ):
                            show_item(self.playlist.next_photo(), fit_mode, instant=False)
                        self._publish_status(
                            current_item=current_item, overrides=overrides, sleeping=False
                        )

                # If fit mode changed from web UI, re-render the current slide immediately.
                if fit_mode != last_fit_mode and current_item is not None:
                    last_fit_mode = fit_mode
                    show_item(current_item, fit_mode, instant=True)

                if self.playlist.total_count == 0:
                    if not showing_onboarding:
                        show_item(None, fit_mode, instant=True)
                        self._publish_status(
                            current_item=None, overrides=overrides, sleeping=False
                        )
                    clock.tick(10)
                    continue

                # Execute user actions or timed slideshow advance
                if advance_action == "reshuffle":
                    self.playlist.reshuffle()
                    show_item(self.playlist.next_photo(), fit_mode)
                elif advance_action == "next":
                    show_item(self.playlist.next_photo(), fit_mode)
                elif advance_action == "prev":
                    show_item(self.playlist.previous_photo(), fit_mode)
                elif current_item is None or (not paused and now_mono - last_slide_at >= interval):
                    show_item(self.playlist.next_photo(), fit_mode)

                self._publish_status(
                    current_item=current_item, overrides=overrides, sleeping=False
                )
                clock.tick(15)
        finally:
            pygame.quit()
