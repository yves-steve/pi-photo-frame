"""Official Google Photos Picker API (v1) client and OAuth2 helper.

Handles OAuth2 token persistence/refresh, interactive and headless manual
authorization, Picker session lifecycle (create/poll/delete), and streaming
downloads of selected photos into the local cache directory.

Uses ONLY the post-March-2025 supported Picker API scope:
    https://www.googleapis.com/auth/photospicker.mediaitems.readonly
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

PICKER_SCOPE = "https://www.googleapis.com/auth/photospicker.mediaitems.readonly"
SCOPES = [PICKER_SCOPE]
PICKER_API_BASE = "https://photospicker.googleapis.com/v1"
MANUAL_REDIRECT_URI = "http://localhost:8085/"

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


# --- Filename & protobuf parsing helpers ---

def _parse_duration_seconds(duration_str: str | None, default: float = 5.0) -> float:
    """Parse Google protobuf duration strings like '5s' or '3.5s'."""
    if not duration_str:
        return default
    cleaned = duration_str.strip().lower()
    if cleaned.endswith("s"):
        cleaned = cleaned[:-1]
    try:
        return max(1.0, float(cleaned))
    except ValueError:
        return default


def _guess_extension(filename: str | None, mime_type: str | None) -> str:
    # Normalize HEIC/HEIF to .jpg since Google baseUrls with =w...-h... serve JPEG.
    if filename:
        ext = Path(filename).suffix.lower()
        if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif"}:
            return ".jpg" if ext in {".heic", ".heif"} else ext
    mime_map = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }
    if mime_type:
        return mime_map.get(mime_type.lower(), ".jpg")
    return ".jpg"


def _safe_filename(item_id: str, original_name: str | None, mime_type: str | None) -> str:
    # Build a deterministic, filesystem-safe filename keyed by Google item ID.
    ext = _guess_extension(original_name, mime_type)
    short_id = _SAFE_NAME_RE.sub("_", item_id)[:24]
    stem = Path(original_name).stem if original_name else "photo"
    safe_stem = _SAFE_NAME_RE.sub("_", stem)[:40].strip("_") or "photo"
    return f"gp_{short_id}_{safe_stem}{ext}"


# --- Picker API data models ---

@dataclass
class PickerSession:
    session_id: str
    picker_uri: str
    media_items_set: bool
    poll_interval_seconds: float
    timeout_seconds: float
    expire_time: str | None = None


@dataclass
class PickedPhoto:
    item_id: str
    base_url: str
    mime_type: str
    filename: str


@dataclass
class ImportSummary:
    session_id: str
    total_selected: int
    downloaded: int
    skipped_existing: int
    skipped_non_photo: int
    failed: int
    saved_files: list[str]


# --- OAuth2 & Picker API client ---

class GooglePhotosPickerClient:
    """Manages OAuth2 credentials and Google Photos Picker API sessions."""

    def __init__(
        self,
        client_secrets_file: Path,
        token_file: Path,
        *,
        http_session: requests.Session | None = None,
    ) -> None:
        self.client_secrets_file = client_secrets_file
        self.token_file = token_file
        self._http = http_session or requests.Session()
        self._pending_flow: InstalledAppFlow | None = None

    def has_client_secrets(self) -> bool:
        return self.client_secrets_file.exists()

    def load_credentials(self) -> Credentials | None:
        if not self.token_file.exists():
            return None
        try:
            creds = Credentials.from_authorized_user_file(str(self.token_file), SCOPES)
        except Exception:
            return None

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(GoogleAuthRequest())
            self._save_credentials(creds)
        return creds if creds and creds.valid else None

    def is_authorized(self) -> bool:
        try:
            return self.load_credentials() is not None
        except Exception:
            return False

    def _save_credentials(self, creds: Credentials) -> None:
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.token_file.with_suffix(".json.tmp")
        tmp.write_text(creds.to_json(), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.token_file)

    def authorize_local_browser(self, port: int = 8085) -> Credentials:
        """Run interactive localhost OAuth flow (works on desktop or via SSH port forwarding)."""
        if not self.client_secrets_file.exists():
            raise FileNotFoundError(
                f"Google OAuth client secrets file not found: {self.client_secrets_file}"
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            str(self.client_secrets_file), SCOPES
        )
        creds = flow.run_local_server(
            host="localhost",
            port=port,
            open_browser=True,
            access_type="offline",
            prompt="consent",
        )
        self._save_credentials(creds)
        return creds

    def start_manual_auth(self) -> str:
        """Create a Google OAuth consent URL for headless/LAN setup.

        Because Google Desktop OAuth only allows localhost redirect URIs, the user
        opens this URL on their phone/laptop, approves access, and pastes the
        resulting http://localhost:8085/?code=... URL (or raw code) back into the UI.
        """
        if not self.client_secrets_file.exists():
            raise FileNotFoundError(
                f"Google OAuth client secrets file not found: {self.client_secrets_file}"
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            str(self.client_secrets_file),
            SCOPES,
            redirect_uri=MANUAL_REDIRECT_URI,
        )
        auth_url, _state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
        )
        self._pending_flow = flow
        return auth_url

    def finish_manual_auth(self, redirect_url_or_code: str) -> Credentials:
        """Exchange the pasted redirect URL or authorization code for OAuth tokens."""
        if self._pending_flow is None:
            raise RuntimeError("No pending OAuth flow. Start authorization first.")

        raw = redirect_url_or_code.strip()
        code = raw
        if "code=" in raw:
            parsed = urlparse(raw)
            query = parse_qs(parsed.query)
            codes = query.get("code")
            if not codes:
                raise ValueError("Could not find 'code' parameter in the pasted URL.")
            code = codes[0]

        self._pending_flow.fetch_token(code=code)
        creds = self._pending_flow.credentials
        self._save_credentials(creds)
        self._pending_flow = None
        return creds

    def _auth_headers(self) -> dict[str, str]:
        creds = self.load_credentials()
        if creds is None or not creds.token:
            raise RuntimeError(
                "Google Photos is not authorized. Complete OAuth setup first."
            )
        return {"Authorization": f"Bearer {creds.token}"}

    @staticmethod
    def _parse_session(data: dict[str, Any]) -> PickerSession:
        polling = data.get("pollingConfig") or {}
        return PickerSession(
            session_id=str(data["id"]),
            picker_uri=str(data.get("pickerUri", "")),
            media_items_set=bool(data.get("mediaItemsSet", False)),
            poll_interval_seconds=_parse_duration_seconds(polling.get("pollInterval"), 5.0),
            timeout_seconds=_parse_duration_seconds(polling.get("timeoutIn"), 1800.0),
            expire_time=data.get("expireTime"),
        )

    def create_session(self) -> PickerSession:
        """Create a new Google Photos Picker session."""
        resp = self._http.post(
            f"{PICKER_API_BASE}/sessions",
            headers={**self._auth_headers(), "Content-Type": "application/json"},
            json={},
            timeout=20,
        )
        resp.raise_for_status()
        return self._parse_session(resp.json())

    def get_session(self, session_id: str) -> PickerSession:
        """Fetch current status of a Picker session (including mediaItemsSet)."""
        resp = self._http.get(
            f"{PICKER_API_BASE}/sessions/{session_id}",
            headers=self._auth_headers(),
            timeout=20,
        )
        resp.raise_for_status()
        return self._parse_session(resp.json())

    def delete_session(self, session_id: str) -> None:
        """Clean up a finished Picker session."""
        try:
            self._http.delete(
                f"{PICKER_API_BASE}/sessions/{session_id}",
                headers=self._auth_headers(),
                timeout=15,
            )
        except Exception:
            pass

    def list_media_items(self, session_id: str, page_size: int = 100) -> list[PickedPhoto]:
        """List all selected PHOTO items across all pages of a completed session."""
        items: list[PickedPhoto] = []
        page_token: str | None = None

        while True:
            params: dict[str, Any] = {
                "sessionId": session_id,
                "pageSize": min(100, max(1, page_size)),
            }
            if page_token:
                params["pageToken"] = page_token

            resp = self._http.get(
                f"{PICKER_API_BASE}/mediaItems",
                headers=self._auth_headers(),
                params=params,
                timeout=30,
            )
            resp.raise_for_status()
            payload = resp.json()

            for entry in payload.get("mediaItems", []):
                if entry.get("type") != "PHOTO":
                    continue
                media_file = entry.get("mediaFile") or {}
                base_url = media_file.get("baseUrl")
                if not base_url:
                    continue
                items.append(
                    PickedPhoto(
                        item_id=str(entry.get("id", "")),
                        base_url=str(base_url),
                        mime_type=str(media_file.get("mimeType", "image/jpeg")),
                        filename=str(media_file.get("filename", "photo.jpg")),
                    )
                )

            page_token = payload.get("nextPageToken")
            if not page_token:
                break

        return items

    def download_session_photos(
        self,
        session_id: str,
        dest_dir: Path,
        *,
        max_width: int = 1920,
        max_height: int = 1080,
        cleanup_session: bool = True,
    ) -> ImportSummary:
        """Download all picked photos from a completed Picker session into dest_dir.

        Google Photos Picker API requires the OAuth Bearer token header on every
        baseUrl fetch. Requesting '=w{max_width}-h{max_height}' delivers pre-sized
        JPEG/PNG images that fit cleanly on a Raspberry Pi 3 without filling the SD card.
        """
        dest_dir.mkdir(parents=True, exist_ok=True)

        # Fetch all items (including counting non-photos for clear UX reporting).
        all_entries: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"sessionId": session_id, "pageSize": 100}
            if page_token:
                params["pageToken"] = page_token
            resp = self._http.get(
                f"{PICKER_API_BASE}/mediaItems",
                headers=self._auth_headers(),
                params=params,
                timeout=30,
            )
            resp.raise_for_status()
            payload = resp.json()
            all_entries.extend(payload.get("mediaItems", []))
            page_token = payload.get("nextPageToken")
            if not page_token:
                break

        downloaded = 0
        skipped_existing = 0
        skipped_non_photo = 0
        failed = 0
        saved_files: list[str] = []

        headers = self._auth_headers()
        size_suffix = f"=w{max_width}-h{max_height}"

        for entry in all_entries:
            if entry.get("type") != "PHOTO":
                skipped_non_photo += 1
                continue
            media_file = entry.get("mediaFile") or {}
            base_url = media_file.get("baseUrl")
            item_id = str(entry.get("id", ""))
            if not base_url or not item_id:
                failed += 1
                continue

            filename = _safe_filename(
                item_id,
                media_file.get("filename"),
                media_file.get("mimeType"),
            )
            target = dest_dir / filename
            if target.exists() and target.stat().st_size > 0:
                skipped_existing += 1
                continue

            download_url = f"{base_url}{size_suffix}"
            tmp = target.with_suffix(target.suffix + ".part")
            try:
                with self._http.get(
                    download_url, headers=headers, stream=True, timeout=60
                ) as img_resp:
                    img_resp.raise_for_status()
                    with tmp.open("wb") as fh:
                        for chunk in img_resp.iter_content(chunk_size=65536):
                            if chunk:
                                fh.write(chunk)
                os.replace(tmp, target)
                downloaded += 1
                saved_files.append(filename)
            except Exception:
                failed += 1
                tmp.unlink(missing_ok=True)

        if cleanup_session:
            self.delete_session(session_id)

        return ImportSummary(
            session_id=session_id,
            total_selected=len(all_entries),
            downloaded=downloaded,
            skipped_existing=skipped_existing,
            skipped_non_photo=skipped_non_photo,
            failed=failed,
            saved_files=saved_files,
        )

    def wait_and_import(
        self,
        session: PickerSession,
        dest_dir: Path,
        *,
        max_width: int = 1920,
        max_height: int = 1080,
        max_wait_seconds: float = 900.0,
    ) -> ImportSummary:
        """Poll a session until mediaItemsSet is True, then download the selected photos."""
        deadline = time.monotonic() + min(max_wait_seconds, session.timeout_seconds)
        poll_interval = session.poll_interval_seconds

        while time.monotonic() < deadline:
            current = self.get_session(session.session_id)
            if current.media_items_set:
                return self.download_session_photos(
                    session.session_id,
                    dest_dir,
                    max_width=max_width,
                    max_height=max_height,
                    cleanup_session=True,
                )
            poll_interval = current.poll_interval_seconds
            time.sleep(poll_interval)

        self.delete_session(session.session_id)
        raise TimeoutError("Timed out waiting for photo selection in Google Photos Picker.")
