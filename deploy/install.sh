#!/usr/bin/env bash
# One-command installer for Raspberry Pi OS Lite (64-bit, Bookworm / Trixie) on Raspberry Pi 4.
# Run as: sudo ./deploy/install.sh [linux-username]
set -euo pipefail

# Ensure the script runs with root privileges so it can install packages and system services.
if [[ "$(id -u)" -ne 0 ]]; then
  echo "Please run as root: sudo $0 [username]" >&2
  exit 1
fi

# Determine which non-root Linux user will own and run the photo frame services.
FRAME_USER="${1:-${SUDO_USER:-pi}}"
if ! id "${FRAME_USER}" >/dev/null 2>&1; then
  echo "User '${FRAME_USER}' does not exist. Pass your Pi username: sudo $0 <user>" >&2
  exit 1
fi

# Define repository source path and target system directories.
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="/opt/pi-photo-frame"
CONFIG_DIR="/etc/pi-photo-frame"
DATA_DIR="/var/lib/pi-photo-frame"
USB_ROOT="/media/photoframe"

# Install required Python, SDL2/DRM graphics, image decoding, and USB filesystem packages.
echo "==> Installing system dependencies (SDL2/KMS, Pillow, exFAT/NTFS USB support)..."
apt-get update
apt-get install -y --no-install-recommends \
  python3 \
  python3-venv \
  python3-pip \
  python3-pygame \
  libsdl2-2.0-0 \
  libsdl2-image-2.0-0 \
  libsdl2-ttf-2.0-0 \
  libjpeg62-turbo \
  libopenjp2-7 \
  libwebp7 \
  libdrm2 \
  libgbm1 \
  exfatprogs \
  ntfs-3g \
  dosfstools \
  rclone

# Create target directories and copy application files into /opt/pi-photo-frame.
echo "==> Copying project to ${INSTALL_DIR}..."
mkdir -p "${INSTALL_DIR}" "${CONFIG_DIR}" "${DATA_DIR}/local" "${DATA_DIR}/google-photos" "${DATA_DIR}/state" "${USB_ROOT}"
cp -r "${REPO_DIR}/pyproject.toml" "${REPO_DIR}/requirements.txt" "${REPO_DIR}/requirements-pinned.txt" "${REPO_DIR}/README.md" "${REPO_DIR}/config.example.yaml" "${REPO_DIR}/src" "${INSTALL_DIR}/"

# Create a virtualenv that inherits system-site-packages (for apt's prebuilt pygame) and install the app.
echo "==> Creating Python virtual environment (reusing apt pygame for fast ARM install)..."
python3 -m venv --system-site-packages "${INSTALL_DIR}/.venv"
"${INSTALL_DIR}/.venv/bin/pip" install --no-cache-dir -c "${INSTALL_DIR}/requirements-pinned.txt" -e "${INSTALL_DIR}"

# Seed a default config file on first install without overwriting existing user configuration.
if [[ ! -f "${CONFIG_DIR}/config.yaml" ]]; then
  cp "${INSTALL_DIR}/config.example.yaml" "${CONFIG_DIR}/config.yaml"
  echo "==> Created default config at ${CONFIG_DIR}/config.yaml"
fi
if [[ ! -f "${CONFIG_DIR}/gdrive-sync.conf" ]]; then
  cp "${REPO_DIR}/deploy/gdrive-sync.conf.example" "${CONFIG_DIR}/gdrive-sync.conf"
  echo "==> Created default Google Drive sync config at ${CONFIG_DIR}/gdrive-sync.conf"
fi

# Install the USB auto-mount script, Google Drive sync helper, udev rules, and systemd units.
echo "==> Installing read-only USB auto-mount helper, Google Drive sync helper, and udev rules..."
install -m 0755 "${REPO_DIR}/deploy/scripts/usb-mount.sh" /usr/local/bin/pi-photo-frame-usb-mount.sh
install -m 0755 "${REPO_DIR}/deploy/scripts/gdrive-sync.sh" /usr/local/bin/pi-photo-frame-gdrive-sync.sh
install -m 0644 "${REPO_DIR}/deploy/udev/99-pi-photo-frame-usb.rules" /etc/udev/rules.d/99-pi-photo-frame-usb.rules
install -m 0644 "${REPO_DIR}/deploy/systemd/pi-photo-frame-usb@.service" /etc/systemd/system/pi-photo-frame-usb@.service

# Install systemd units for the slideshow, web UI, update checker, and optional Google Drive sync.
echo "==> Installing systemd services for user '${FRAME_USER}'..."
sed "s/^User=pi$/User=${FRAME_USER}/; s/^Group=pi$/Group=${FRAME_USER}/" \
  "${REPO_DIR}/deploy/systemd/pi-photo-frame.service" > /etc/systemd/system/pi-photo-frame.service
sed "s/^User=pi$/User=${FRAME_USER}/; s/^Group=pi$/Group=${FRAME_USER}/" \
  "${REPO_DIR}/deploy/systemd/pi-photo-frame-web.service" > /etc/systemd/system/pi-photo-frame-web.service

sed "s/^User=pi$/User=${FRAME_USER}/; s/^Group=pi$/Group=${FRAME_USER}/" \
  "${REPO_DIR}/deploy/systemd/pi-photo-frame-update-check.service" > /etc/systemd/system/pi-photo-frame-update-check.service
install -m 0644 "${REPO_DIR}/deploy/systemd/pi-photo-frame-update-check.timer" /etc/systemd/system/pi-photo-frame-update-check.timer

sed "s/^User=pi$/User=${FRAME_USER}/; s/^Group=pi$/Group=${FRAME_USER}/" \
  "${REPO_DIR}/deploy/systemd/pi-photo-frame-gdrive-sync.service" > /etc/systemd/system/pi-photo-frame-gdrive-sync.service
install -m 0644 "${REPO_DIR}/deploy/systemd/pi-photo-frame-gdrive-sync.timer" /etc/systemd/system/pi-photo-frame-gdrive-sync.timer

# Grant the service user access to display/input devices and ownership of app directories.
usermod -aG video,render,input "${FRAME_USER}" || true
chown -R "${FRAME_USER}:${FRAME_USER}" "${DATA_DIR}" "${CONFIG_DIR}" "${INSTALL_DIR}"

# Reload udev/systemd configurations, enable units on boot, and start or restart them now.
echo "==> Reloading udev and starting/restarting services..."
udevadm control --reload-rules
udevadm trigger --subsystem-match=block
systemctl daemon-reload
systemctl enable pi-photo-frame-web.service pi-photo-frame.service pi-photo-frame-update-check.timer
systemctl restart pi-photo-frame-web.service pi-photo-frame.service pi-photo-frame-update-check.timer
if systemctl is-enabled --quiet pi-photo-frame-gdrive-sync.timer 2>/dev/null; then
  systemctl restart pi-photo-frame-gdrive-sync.timer
fi

# Display the web UI URL, key file paths, and log command for the user.
IP_ADDR="$(hostname -I | awk '{print $1}')"
echo ""
echo "=================================================================="
echo " Pi Photo Frame installed and running!"
echo "  - Web control panel & Google Photos Picker: http://${IP_ADDR:-photoframe.local}:8080"
echo "  - Config file:        ${CONFIG_DIR}/config.yaml"
echo "  - Google Drive sync:  ${CONFIG_DIR}/gdrive-sync.conf (optional; enable pi-photo-frame-gdrive-sync.timer)"
echo "  - Local SD photos:    ${DATA_DIR}/local"
echo "  - USB auto-mount dir: ${USB_ROOT}"
echo "  - Logs:               journalctl -u pi-photo-frame -f"
echo "=================================================================="
