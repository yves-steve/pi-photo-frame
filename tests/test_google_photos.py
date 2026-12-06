"""Tests for the official Google Photos Picker API client."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pi_photo_frame.google_photos import GooglePhotosPickerClient, PICKER_API_BASE


# --- Fake HTTP & credential stubs ---

class _FakeResponse:
    # Minimal requests.Response stand-in for Picker JSON and image byte streams.
    def __init__(self, json_data: Any = None, content: bytes = b"", status_code: int = 200):
        self._json = json_data
        self._content = content
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        return self._json

    def iter_content(self, chunk_size: int = 65536):
        yield self._content

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeHttpSession:
    # Records outbound API/media requests and simulates paginated Picker responses.
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, str], dict[str, Any] | None]] = []
        self.deleted: list[str] = []

    def post(self, url: str, headers=None, json=None, timeout=None):
        self.calls.append(("POST", url, headers or {}, json))
        return _FakeResponse(
            {
                "id": "sess-123",
                "pickerUri": "https://photospicker.google.com/session/sess-123",
                "mediaItemsSet": False,
                "pollingConfig": {"pollInterval": "3s", "timeoutIn": "600s"},
            }
        )

    def get(self, url: str, headers=None, params=None, stream=False, timeout=None):
        self.calls.append(("GET", url, headers or {}, params))
        if url == f"{PICKER_API_BASE}/sessions/sess-123":
            return _FakeResponse(
                {
                    "id": "sess-123",
                    "pickerUri": "https://photospicker.google.com/session/sess-123",
                    "mediaItemsSet": True,
                    "pollingConfig": {"pollInterval": "3s", "timeoutIn": "600s"},
                }
            )
        if url == f"{PICKER_API_BASE}/mediaItems":
            if (params or {}).get("pageToken") == "page2":
                return _FakeResponse(
                    {
                        "mediaItems": [
                            {
                                "id": "vid-99",
                                "type": "VIDEO",
                                "mediaFile": {
                                    "baseUrl": "https://lh3.googleusercontent.com/vid99",
                                    "mimeType": "video/mp4",
                                    "filename": "clip.mp4",
                                },
                            }
                        ]
                    }
                )
            return _FakeResponse(
                {
                    "mediaItems": [
                        {
                            "id": "photo-1",
                            "type": "PHOTO",
                            "mediaFile": {
                                "baseUrl": "https://lh3.googleusercontent.com/p1",
                                "mimeType": "image/jpeg",
                                "filename": "Summer Trip.JPG",
                            },
                        }
                    ],
                    "nextPageToken": "page2",
                }
            )
        if url.startswith("https://lh3.googleusercontent.com/p1"):
            return _FakeResponse(content=b"\xff\xd8\xffFAKEJPEG")
        raise AssertionError(f"Unexpected GET {url}")

    def delete(self, url: str, headers=None, timeout=None):
        self.deleted.append(url)
        return _FakeResponse({})


class _StubCreds:
    valid = True
    expired = False
    refresh_token = "ref"
    token = "test-access-token"


def test_picker_session_download_uses_bearer_auth_and_deduplicates(tmp_path: Path) -> None:
    # Wire the client to the fake HTTP session and stub OAuth credentials.
    http = _FakeHttpSession()
    client = GooglePhotosPickerClient(
        tmp_path / "client_secret.json",
        tmp_path / "token.json",
        http_session=http,  # type: ignore[arg-type]
    )
    client.load_credentials = lambda: _StubCreds()  # type: ignore[method-assign]

    # Create and poll a Picker session.
    session = client.create_session()
    assert session.session_id == "sess-123"
    assert session.poll_interval_seconds == 3.0
    assert session.media_items_set is False

    polled = client.get_session("sess-123")
    assert polled.media_items_set is True

    # Download picked items and verify non-photo (VIDEO) skipping and file contents.
    dest = tmp_path / "google-photos"
    summary = client.download_session_photos(
        "sess-123", dest, max_width=1920, max_height=1080
    )

    assert summary.total_selected == 2
    assert summary.downloaded == 1
    assert summary.skipped_non_photo == 1
    assert summary.skipped_existing == 0
    assert summary.failed == 0
    assert len(summary.saved_files) == 1

    saved_path = dest / summary.saved_files[0]
    assert saved_path.read_bytes() == b"\xff\xd8\xffFAKEJPEG"

    # Verify Bearer auth header and size suffix were sent on the baseUrl download.
    download_calls = [
        call for call in http.calls if call[1].startswith("https://lh3.googleusercontent.com/p1")
    ]
    assert len(download_calls) == 1
    assert download_calls[0][1].endswith("=w1920-h1080")
    assert download_calls[0][2]["Authorization"] == "Bearer test-access-token"

    # Verify session was cleaned up.
    assert http.deleted == [f"{PICKER_API_BASE}/sessions/sess-123"]

    # Second import of the same item skips re-downloading.
    summary2 = client.download_session_photos(
        "sess-123", dest, max_width=1920, max_height=1080, cleanup_session=False
    )
    assert summary2.downloaded == 0
    assert summary2.skipped_existing == 1
