"""Command-line interface for pi-photo-frame.

Provides subcommands to run the fullscreen slideshow (`run`), start the mobile
web control panel (`web`), authorize Google Photos (`auth`), inspect photo
sources (`scan`), and check for newer GitHub releases (`check-update`).
"""

from __future__ import annotations

import argparse
import logging
import sys

from .config import load_config
from .display import SlideshowApp
from .google_photos import GooglePhotosPickerClient
from .sources import scan_sources
from .updater import check_latest_release
from .web import create_web_app


# --- Subcommand handlers ---

def _cmd_run(args: argparse.Namespace) -> int:
    # Start the Pygame KMS/DRM slideshow (or desktop preview window).
    cfg = load_config(args.config)
    app = SlideshowApp(cfg, windowed=args.windowed)
    app.run()
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    # Start the threaded Flask web server for remote control and Google Photos Picker.
    cfg = load_config(args.config)
    app = create_web_app(cfg)
    app.run(host=cfg.web.host, port=cfg.web.port, threaded=True)
    return 0


def _cmd_auth(args: argparse.Namespace) -> int:
    # Authorize the Google Photos Picker OAuth2 client via manual copy/paste or local browser.
    cfg = load_config(args.config)
    cfg.ensure_directories()
    client = GooglePhotosPickerClient(
        cfg.google_photos.client_secrets_file,
        cfg.google_photos.token_file,
    )
    if args.no_browser:
        url = client.start_manual_auth()
        print("\n1. Open this URL in any browser and approve access:\n")
        print(f"   {url}\n")
        print("2. Your browser will redirect to http://localhost:8085/?code=...")
        print("   (it may say 'site cannot be reached' — that is expected).")
        pasted = input("\nPaste the full redirect URL here: ").strip()
        client.finish_manual_auth(pasted)
    else:
        client.authorize_local_browser(port=args.port)
    print(f"Authorized! Token saved to {cfg.google_photos.token_file}")
    return 0


def _cmd_scan(args: argparse.Namespace) -> int:
    # Scan all enabled photo sources and print counts per source and USB volume.
    cfg = load_config(args.config)
    snapshot = scan_sources(cfg.sources)
    print(f"Total photos found: {len(snapshot.photos)}")
    print(f"  USB / Card reader : {snapshot.counts_by_source['usb']}")
    print(f"  Pi SD local folder: {snapshot.counts_by_source['local']}")
    print(f"  Google Photos     : {snapshot.counts_by_source['google_photos']}")
    if snapshot.usb_volumes:
        print(f"  Mounted USB drives: {', '.join(snapshot.usb_volumes)}")
    return 0


def _cmd_check_update(args: argparse.Namespace) -> int:
    # Query GitHub Releases for a newer version and print the comparison result.
    cfg = load_config(args.config)
    try:
        info = check_latest_release(cfg.runtime.state_dir)
    except Exception as exc:
        print(f"Update check failed: {exc}", file=sys.stderr)
        return 1
    if info.available:
        print(f"Update available: {info.current} -> {info.latest} ({info.url})")
    else:
        print(f"Up to date ({info.current}).")
    return 0


# --- Argument parser & entry point ---

def build_parser() -> argparse.ArgumentParser:
    # Configure global flags (--config, --verbose) and register all subcommands.
    parser = argparse.ArgumentParser(
        prog="pi-photo-frame",
        description="Lightweight Raspberry Pi 4 photo frame (USB, SD card, Google Photos Picker).",
    )
    parser.add_argument(
        "-c",
        "--config",
        default=None,
        help="Path to config.yaml (defaults to /etc/pi-photo-frame/config.yaml or ./config.yaml)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable debug logging"
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Start the fullscreen photo slideshow")
    p_run.add_argument(
        "--windowed",
        action="store_true",
        help="Run in a 960x540 desktop window (for local testing)",
    )
    p_run.set_defaults(func=_cmd_run)

    p_web = sub.add_parser("web", help="Start the mobile Web UI & Google Photos Picker server")
    p_web.set_defaults(func=_cmd_web)

    p_auth = sub.add_parser("auth", help="Authorize Google Photos Picker API OAuth token")
    p_auth.add_argument(
        "--no-browser",
        action="store_true",
        help="Print consent URL and paste back the localhost redirect URL (ideal over SSH)",
    )
    p_auth.add_argument("--port", type=int, default=8085, help="Local OAuth callback port")
    p_auth.set_defaults(func=_cmd_auth)

    p_scan = sub.add_parser("scan", help="Scan configured sources and print photo counts")
    p_scan.set_defaults(func=_cmd_scan)

    p_update = sub.add_parser(
        "check-update", help="Check GitHub for a newer release (notify only; never installs)"
    )
    p_update.set_defaults(func=_cmd_check_update)

    return parser


def main(argv: list[str] | None = None) -> int:
    # Parse CLI arguments, configure logging, and dispatch to the selected subcommand.
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
