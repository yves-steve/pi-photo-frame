#!/usr/bin/env bash
# Mirrors a shared Google Drive folder into a dedicated subfolder under
# /var/lib/pi-photo-frame/local/gdrive using rclone.
#
# Additions and deletions in Google Drive are reflected locally on every run,
# and the pi-photo-frame slideshow picks up changes automatically within seconds.
set -euo pipefail

CONF_FILE="${GDRIVE_SYNC_CONF:-/etc/pi-photo-frame/gdrive-sync.conf}"
if [[ -f "${CONF_FILE}" ]]; then
  # shellcheck source=/dev/null
  source "${CONF_FILE}"
fi

GDRIVE_REMOTE="${GDRIVE_REMOTE:-}"
LOCAL_DEST="${LOCAL_DEST:-/var/lib/pi-photo-frame/local/gdrive}"
MAX_FILE_SIZE="${MAX_FILE_SIZE:-50M}"
EXTRA_RCLONE_FLAGS="${EXTRA_RCLONE_FLAGS:-}"

if [[ -z "${GDRIVE_REMOTE}" ]]; then
  echo "pi-photo-frame-gdrive-sync: GDRIVE_REMOTE is empty in ${CONF_FILE}; skipping sync."
  exit 0
fi

# Guard against accidental misconfiguration that could wipe a parent directory.
NORM_DEST="${LOCAL_DEST%/}"
case "${NORM_DEST}" in
  ""|"/var"|"/var/lib"|"/var/lib/pi-photo-frame"|"/var/lib/pi-photo-frame/local"|"/home"|"/etc"|"/tmp")
    echo "pi-photo-frame-gdrive-sync: refusing unsafe LOCAL_DEST='${LOCAL_DEST}'. Use a dedicated subfolder (e.g. /var/lib/pi-photo-frame/local/gdrive)." >&2
    exit 1
    ;;
esac

if [[ "${GDRIVE_REMOTE}" != *:* ]]; then
  echo "pi-photo-frame-gdrive-sync: GDRIVE_REMOTE='${GDRIVE_REMOTE}' must be in '<remote>:<folder>' format (e.g. 'gdrive:PhotoFrame')." >&2
  exit 1
fi

if ! command -v rclone >/dev/null 2>&1; then
  echo "pi-photo-frame-gdrive-sync: rclone is not installed. Run: sudo apt-get install -y rclone" >&2
  exit 1
fi

REMOTE_NAME="${GDRIVE_REMOTE%%:*}:"
if ! rclone listremotes 2>/dev/null | grep -Fxq "${REMOTE_NAME}"; then
  echo "pi-photo-frame-gdrive-sync: rclone remote '${REMOTE_NAME}' not found for user '$(id -un)'. Run 'rclone config' first." >&2
  exit 1
fi

# Prevent overlapping sync runs (e.g. manual run while the timer is already syncing).
LOCK_FILE="${XDG_RUNTIME_DIR:-/tmp}/pi-photo-frame-gdrive-sync.lock"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "pi-photo-frame-gdrive-sync: another sync is already running; skipping."
  exit 0
fi

mkdir -p "${LOCAL_DEST}"

EXTRA_ARGS=()
if [[ -n "${EXTRA_RCLONE_FLAGS}" ]]; then
  read -r -a EXTRA_ARGS <<< "${EXTRA_RCLONE_FLAGS}"
fi

# Note: rclone evaluates filter rules in order, so hidden-file excludes must
# come before the image-extension include rule.
rclone sync "${GDRIVE_REMOTE}" "${LOCAL_DEST}" \
  --fast-list \
  --ignore-case \
  --exclude ".*" \
  --exclude "*/.*" \
  --include "*.{jpg,jpeg,png,webp,bmp,gif,heic,heif}" \
  --delete-excluded \
  --max-size "${MAX_FILE_SIZE}" \
  --drive-skip-gdocs \
  --transfers 2 \
  --checkers 4 \
  --contimeout 30s \
  --timeout 60s \
  --retries 2 \
  --stats-one-line \
  --log-level INFO \
  ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}

# Clean up any now-empty subfolders left behind after deletions in Drive.
find "${LOCAL_DEST}" -mindepth 1 -type d -empty -delete 2>/dev/null || true
