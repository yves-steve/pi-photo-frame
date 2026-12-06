"""Mobile-friendly Flask web UI for controlling the frame and importing from Google Photos Picker.

Serves a responsive dashboard for playback controls (prev/next/pause/reshuffle/rescan),
source toggles, interval and framing settings, Google Photos Picker OAuth/import
workflows, and a JSON status endpoint (`/api/status`).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from urllib.parse import urlsplit

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template_string,
    request,
    url_for,
)

from .config import AppConfig
from .control import ControlBridge
from .google_photos import GooglePhotosPickerClient, ImportSummary, PickerSession
from .imaging import make_qr_png_bytes
from .sources import scan_sources
from .updater import read_cached_update

logger = logging.getLogger(__name__)

# --- CSRF origin helper & Picker job state ---

_DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin_tuple(url: str) -> tuple[str, str, int] | None:
    """Normalize a URL into (scheme, lowercased_hostname, port), or None if invalid."""
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        hostname = (parsed.hostname or "").lower()
        if not scheme or not hostname:
            return None
        port = parsed.port if parsed.port is not None else _DEFAULT_PORTS.get(scheme)
        if port is None:
            return None
        return (scheme, hostname, port)
    except ValueError:
        return None


@dataclass
class ActivePickerJob:
    session: PickerSession
    state: str = "waiting"  # waiting | downloading | done | error
    message: str = "Open Google Photos on your phone and select the photos you want."
    summary: ImportSummary | None = None
    started_at: float = field(default_factory=time.monotonic)


# --- Inline HTML template for the mobile web dashboard ---

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Pi Photo Frame</title>
  <style>
    :root {
      --bg: #0f1419;
      --card: #19222c;
      --border: #2a3746;
      --text: #eef3f8;
      --muted: #9fb0c3;
      --accent: #4da3ff;
      --ok: #3ddc97;
      --warn: #ffb84d;
      --danger: #ff6b6b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 16px; background: var(--bg); color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      max-width: 720px; margin-inline: auto;
    }
    h1 { font-size: 1.4rem; margin: 0 0 12px; }
    h2 { font-size: 1.05rem; margin: 0 0 10px; color: var(--accent); }
    .card {
      background: var(--card); border: 1px solid var(--border);
      border-radius: 12px; padding: 16px; margin-bottom: 14px;
    }
    .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
    .stat {
      background: #121a22; border: 1px solid var(--border); border-radius: 8px;
      padding: 10px; text-align: center;
    }
    .stat strong { display: block; font-size: 1.3rem; }
    .stat span { font-size: 0.8rem; color: var(--muted); }
    .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    button, .btn {
      background: #243344; color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 10px 14px; font-size: 0.95rem; cursor: pointer;
      text-decoration: none; display: inline-block;
    }
    button.primary, .btn.primary { background: var(--accent); color: #081018; font-weight: 600; border: none; }
    button.danger { background: #3b1d22; color: #ffb3b3; border-color: #6b2d35; }
    input, select {
      background: #121a22; color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 8px 10px; font-size: 0.95rem;
    }
    .muted { color: var(--muted); font-size: 0.9rem; }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 999px; font-size: 0.8rem; background: #1e2d3d; }
    .badge.ok { background: #153a2b; color: var(--ok); }
    .badge.warn { background: #3b2c12; color: var(--warn); }
    .qr { background: #fff; padding: 8px; border-radius: 8px; max-width: 210px; display: block; margin: 12px auto; }
    label.toggle { display: flex; align-items: center; gap: 6px; margin-right: 12px; }
  </style>
</head>
<body>
  <h1>Raspberry Pi Photo Frame</h1>

  {% if update %}
  <div class="card">
    <h2>Update available</h2>
    <p style="margin:0;">
      Version <b>{{ update.latest }}</b> is out (you have {{ update.current }}).
      <a href="{{ update.url }}" target="_blank" rel="noopener">Release notes</a><br>
      To update, SSH in, then run <code>git pull &amp;&amp; sudo ./deploy/install.sh</code> from your clone.
    </p>
  </div>
  {% endif %}

  <div class="card">
    <h2>Now Showing</h2>
    <p style="margin:0 0 8px;">
      <strong>{{ status.current_photo or "No photo active" }}</strong>
      {% if status.current_source %}<span class="badge">{{ status.current_source }}</span>{% endif %}
      {% if status.paused %}<span class="badge warn">Paused</span>{% endif %}
      {% if status.sleeping %}<span class="badge warn">Night Sleep</span>{% endif %}
    </p>
    <div class="grid" style="margin-bottom:12px;">
      <div class="stat"><strong>{{ snapshot.counts_by_source.usb }}</strong><span>USB / Card</span></div>
      <div class="stat"><strong>{{ snapshot.counts_by_source.local }}</strong><span>Pi SD Folder</span></div>
      <div class="stat"><strong>{{ snapshot.counts_by_source.google_photos }}</strong><span>Google Photos</span></div>
    </div>
    {% if snapshot.usb_volumes %}
      <p class="muted" style="margin:0 0 10px;">Connected drives: {{ snapshot.usb_volumes | join(", ") }}</p>
    {% endif %}
    <div class="row">
      <form method="post" action="{{ url_for('action', name='prev') }}"><button type="submit">Prev</button></form>
      <form method="post" action="{{ url_for('toggle_pause') }}">
        <button type="submit" class="primary">{{ "Resume" if overrides.paused else "Pause" }}</button>
      </form>
      <form method="post" action="{{ url_for('action', name='next') }}"><button type="submit">Next</button></form>
      <form method="post" action="{{ url_for('action', name='reshuffle') }}"><button type="submit">Reshuffle</button></form>
      <form method="post" action="{{ url_for('action', name='rescan') }}"><button type="submit">Rescan Drives</button></form>
    </div>
  </div>

  <div class="card">
    <h2>Google Photos Picker</h2>
    {% if not gp_has_secrets %}
      <span class="badge warn">Credentials missing</span>
      <p class="muted">
        Place your Google Cloud Desktop OAuth JSON at
        <code>{{ config.google_photos.client_secrets_file }}</code>, then refresh this page.
      </p>
    {% elif not gp_authorized %}
      <span class="badge warn">Not connected</span>
      <p class="muted">
        Authorize read-only Google Photos Picker access once. Click below, approve in Google,
        then paste the <code>http://localhost:8085/?code=...</code> address from your browser's address bar.
      </p>
      <form method="post" action="{{ url_for('google_auth_start') }}" style="margin-bottom:10px;">
        <button type="submit" class="primary">1. Generate Google Sign-In Link</button>
      </form>
      {% if auth_url %}
        <p><a class="btn primary" href="{{ auth_url }}" target="_blank" rel="noopener">Open Google Sign-In</a></p>
        <form method="post" action="{{ url_for('google_auth_finish') }}" class="row">
          <input type="text" name="redirect_url" placeholder="Paste http://localhost:8085/?code=... here" style="flex:1; min-width:220px;" required>
          <button type="submit" class="primary">2. Save Token</button>
        </form>
      {% endif %}
    {% else %}
      <span class="badge ok">Connected</span>
      <p class="muted">
        Pick photos or open an album inside Google Photos. The Pi downloads and shuffles them locally alongside your USB drives.
      </p>
      <div class="row" style="margin-bottom:10px;">
        <form method="post" action="{{ url_for('picker_start') }}">
          <button type="submit" class="primary">Import from Google Photos</button>
        </form>
        {% if snapshot.counts_by_source.google_photos > 0 %}
          <form method="post" action="{{ url_for('google_clear') }}" onsubmit="return confirm('Remove all locally cached Google Photos imports?');">
            <button type="submit" class="danger">Clear Cached Imports ({{ snapshot.counts_by_source.google_photos }})</button>
          </form>
        {% endif %}
      </div>

      {% if picker_job %}
        <div id="picker-box" style="border-top:1px solid var(--border); padding-top:12px; margin-top:10px;">
          <p id="picker-msg"><strong>Status ({{ picker_job.state }}):</strong> {{ picker_job.message }}</p>
          {% if picker_job.state == 'waiting' %}
            <p class="row">
              <a class="btn primary" href="{{ picker_job.session.picker_uri }}" target="_blank" rel="noopener">Open Google Photos Picker</a>
            </p>
            <img class="qr" src="{{ url_for('picker_qr') }}" alt="Google Photos Picker QR Code">
            <p class="muted" style="text-align:center;">Scan with your phone or tap the button above, select photos, then tap Done.</p>
          {% endif %}
        </div>
        <script>
          async function pollPicker() {
            try {
              const r = await fetch("{{ url_for('picker_status') }}");
              const data = await r.json();
              if (!data.active) return;
              document.getElementById("picker-msg").innerHTML =
                "<strong>Status (" + data.state + "):</strong> " + data.message;
              if (data.state === "done") {
                setTimeout(() => window.location.reload(), 1200);
                return;
              }
              if (data.state === "waiting" || data.state === "downloading") {
                setTimeout(pollPicker, 3000);
              }
            } catch (e) {
              setTimeout(pollPicker, 5000);
            }
          }
          pollPicker();
        </script>
      {% endif %}
    {% endif %}
    {% if flash_msg %}<p style="color:var(--ok); margin-bottom:0;">{{ flash_msg }}</p>{% endif %}
    {% if error_msg %}<p style="color:var(--danger); margin-bottom:0;">{{ error_msg }}</p>{% endif %}
  </div>

  <div class="card">
    <h2>Settings &amp; Sources</h2>
    <form method="post" action="{{ url_for('update_settings') }}">
      <div class="row" style="margin-bottom:10px;">
        <label class="toggle">
          <input type="checkbox" name="enable_usb" {% if effective_usb %}checked{% endif %}> USB / Card Reader
        </label>
        <label class="toggle">
          <input type="checkbox" name="enable_local" {% if effective_local %}checked{% endif %}> Pi SD Folder
        </label>
        <label class="toggle">
          <input type="checkbox" name="enable_google_photos" {% if effective_gp %}checked{% endif %}> Google Photos
        </label>
      </div>
      <div class="row">
        <label>Slide interval (sec):
          <input type="number" name="interval_seconds" min="3" max="3600" value="{{ effective_interval|int }}" style="width:90px;">
        </label>
        <label>Framing:
          <select name="fit_mode">
            <option value="blur" {% if effective_fit == 'blur' %}selected{% endif %}>Blur backdrop (no crop)</option>
            <option value="contain" {% if effective_fit == 'contain' %}selected{% endif %}>Contain (black bars)</option>
            <option value="cover" {% if effective_fit == 'cover' %}selected{% endif %}>Fill screen (crop)</option>
          </select>
        </label>
        <button type="submit" class="primary">Save</button>
      </div>
    </form>
  </div>
</body>
</html>
"""


# --- Flask application factory & route handlers ---

def create_web_app(config: AppConfig) -> Flask:
    # Initialize Flask, IPC bridge, Google Photos client, and shared job state.
    config.ensure_directories()
    app = Flask(__name__)
    bridge = ControlBridge(config.runtime.state_dir)
    gp_client = GooglePhotosPickerClient(
        config.google_photos.client_secrets_file,
        config.google_photos.token_file,
    )

    state: dict[str, object] = {
        "auth_url": None,
        "picker_job": None,
        "flash_msg": None,
        "error_msg": None,
    }
    lock = threading.Lock()

    @app.before_request
    def reject_cross_site_posts():
        # CSRF guard: browsers attach Origin (or Referer) to cross-site form posts.
        # Requests without either (curl, scripts) are not browser-driven, so allow them.
        if request.method != "POST":
            return None
        source = request.headers.get("Origin") or request.headers.get("Referer")
        if source:
            source_origin = _origin_tuple(source)
            request_origin = _origin_tuple(request.host_url)
            if source_origin is None or request_origin is None or source_origin != request_origin:
                abort(403)
        return None

    def _poll_picker_worker(job: ActivePickerJob) -> None:
        # Background thread that polls Google Photos until the user finishes picking.
        try:
            deadline = time.monotonic() + min(900.0, job.session.timeout_seconds)
            interval = job.session.poll_interval_seconds
            while time.monotonic() < deadline:
                current = gp_client.get_session(job.session.session_id)
                if current.media_items_set:
                    with lock:
                        job.state = "downloading"
                        job.message = "Selection received! Downloading photos to the Pi..."
                    summary = gp_client.download_session_photos(
                        job.session.session_id,
                        config.sources.google_photos_dir,
                        max_width=config.google_photos.download_max_width,
                        max_height=config.google_photos.download_max_height,
                        cleanup_session=True,
                    )
                    bridge.send_command("rescan")
                    with lock:
                        job.summary = summary
                        job.state = "done"
                        job.message = (
                            f"Imported {summary.downloaded} new photo(s) "
                            f"({summary.skipped_existing} already cached, "
                            f"{summary.skipped_non_photo} video(s) skipped)."
                        )
                    return
                interval = current.poll_interval_seconds
                time.sleep(interval)

            gp_client.delete_session(job.session.session_id)
            with lock:
                job.state = "error"
                job.message = "Picker session timed out before selection completed."
        except Exception as exc:
            logger.exception("Google Photos Picker polling error")
            with lock:
                job.state = "error"
                job.message = f"Import failed: {exc}"

    # --- Dashboard & slideshow control routes ---

    @app.get("/")
    def index():
        overrides = bridge.read_overrides()
        status = bridge.read_status()
        snapshot = scan_sources(
            config.sources,
            enable_usb=overrides.enable_usb,
            enable_local=overrides.enable_local,
            enable_google_photos=overrides.enable_google_photos,
        )
        with lock:
            flash_msg = state["flash_msg"]
            error_msg = state["error_msg"]
            auth_url = state["auth_url"]
            picker_job = state["picker_job"]
            state["flash_msg"] = None
            state["error_msg"] = None

        return render_template_string(
            INDEX_HTML,
            config=config,
            status=status,
            overrides=overrides,
            snapshot=snapshot,
            gp_has_secrets=gp_client.has_client_secrets(),
            gp_authorized=gp_client.is_authorized(),
            auth_url=auth_url,
            picker_job=picker_job,
            update=read_cached_update(config.runtime.state_dir),
            flash_msg=flash_msg,
            error_msg=error_msg,
            effective_usb=(
                config.sources.enable_usb
                if overrides.enable_usb is None
                else overrides.enable_usb
            ),
            effective_local=(
                config.sources.enable_local
                if overrides.enable_local is None
                else overrides.enable_local
            ),
            effective_gp=(
                config.sources.enable_google_photos
                if overrides.enable_google_photos is None
                else overrides.enable_google_photos
            ),
            effective_interval=(
                overrides.interval_seconds
                if overrides.interval_seconds is not None
                else config.display.interval_seconds
            ),
            effective_fit=overrides.fit_mode or config.display.fit_mode,
        )

    @app.post("/action/<name>")
    def action(name: str):
        if name in {"next", "prev", "reshuffle", "rescan"}:
            bridge.send_command(name)
        return redirect(url_for("index"))

    @app.post("/toggle-pause")
    def toggle_pause():
        overrides = bridge.read_overrides()
        overrides.paused = not overrides.paused
        bridge.save_overrides(overrides)
        return redirect(url_for("index"))

    @app.post("/settings")
    def update_settings():
        overrides = bridge.read_overrides()
        overrides.enable_usb = "enable_usb" in request.form
        overrides.enable_local = "enable_local" in request.form
        overrides.enable_google_photos = "enable_google_photos" in request.form
        try:
            overrides.interval_seconds = max(
                3.0, float(request.form.get("interval_seconds", config.display.interval_seconds))
            )
        except ValueError:
            pass
        fit = request.form.get("fit_mode", "blur")
        if fit in {"blur", "contain", "cover"}:
            overrides.fit_mode = fit
        bridge.save_overrides(overrides)
        bridge.send_command("rescan")
        with lock:
            state["flash_msg"] = "Settings saved."
        return redirect(url_for("index"))

    # --- Google Photos OAuth & Picker routes ---

    @app.post("/google/auth/start")
    def google_auth_start():
        try:
            url = gp_client.start_manual_auth()
            with lock:
                state["auth_url"] = url
        except Exception as exc:
            with lock:
                state["error_msg"] = str(exc)
        return redirect(url_for("index"))

    @app.post("/google/auth/finish")
    def google_auth_finish():
        raw_url = request.form.get("redirect_url", "")
        try:
            gp_client.finish_manual_auth(raw_url)
            with lock:
                state["auth_url"] = None
                state["flash_msg"] = "Google Photos Picker connected successfully!"
        except Exception as exc:
            with lock:
                state["error_msg"] = f"Authorization failed: {exc}"
        return redirect(url_for("index"))

    @app.post("/google/picker/start")
    def picker_start():
        try:
            session = gp_client.create_session()
            job = ActivePickerJob(session=session)
            with lock:
                state["picker_job"] = job
            worker = threading.Thread(
                target=_poll_picker_worker, args=(job,), daemon=True
            )
            worker.start()
        except Exception as exc:
            with lock:
                state["error_msg"] = f"Could not start Picker session: {exc}"
        return redirect(url_for("index"))

    @app.get("/google/picker/status")
    def picker_status():
        with lock:
            job = state["picker_job"]
        if not isinstance(job, ActivePickerJob):
            return jsonify({"active": False})
        return jsonify(
            {
                "active": True,
                "state": job.state,
                "message": job.message,
                "picker_uri": job.session.picker_uri,
            }
        )

    @app.get("/google/picker/qr.png")
    def picker_qr():
        with lock:
            job = state["picker_job"]
        if not isinstance(job, ActivePickerJob):
            return Response(status=404)
        return Response(make_qr_png_bytes(job.session.picker_uri), mimetype="image/png")

    @app.post("/google/clear")
    def google_clear():
        removed = 0
        gp_dir: Path = config.sources.google_photos_dir
        if gp_dir.exists():
            for child in gp_dir.iterdir():
                if child.is_file():
                    try:
                        child.unlink()
                        removed += 1
                    except OSError:
                        pass
        bridge.send_command("rescan")
        with lock:
            state["flash_msg"] = f"Removed {removed} cached Google Photos file(s)."
        return redirect(url_for("index"))

    # --- JSON status API ---

    @app.get("/api/status")
    def api_status():
        status = bridge.read_status()
        return jsonify(
            {
                "total_photos": status.total_photos,
                "counts_by_source": status.counts_by_source,
                "usb_volumes": status.usb_volumes,
                "current_photo": status.current_photo,
                "current_source": status.current_source,
                "paused": status.paused,
                "sleeping": status.sleeping,
                "google_photos_authorized": gp_client.is_authorized(),
            }
        )

    return app
