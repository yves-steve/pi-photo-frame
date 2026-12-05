#!/usr/bin/env bash
# One-command installer for Raspberry Pi OS Lite (64-bit, Bookworm / Trixie) on Raspberry Pi 4.
# Run as: sudo ./deploy/install.sh [linux-username]
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Please run as root: sudo $0 [username]" >&2
  exit 1
fi

FRAME_USER="${1:-${SUDO_USER:-pi}}"
if ! id "${FRAME_USER}" >/dev/null 2>&1; then
  echo "User '${FRAME_USER}' does not exist. Pass your Pi username: sudo $0 <user>" >&2
  exit 1
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="/opt/pi-photo-frame"
CONFIG_DIR="/etc/pi-photo-frame"
DATA_DIR="/var/lib/pi-photo-frame"
USB_ROOT="/media/photoframe"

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
  dosfstools

echo "==> Copying project to ${INSTALL_DIR}..."
mkdir -p "${INSTALL_DIR}" "${CONFIG_DIR}" "${DATA_DIR}/local" "${DATA_DIR}/google-photos" "${DATA_DIR}/state" "${USB_ROOT}"
cp -r "${REPO_DIR}/pyproject.toml" "${REPO_DIR}/requirements.txt" "${REPO_DIR}/requirements-pinned.txt" "${REPO_DIR}/README.md" "${REPO_DIR}/config.example.yaml" "${REPO_DIR}/src" "${INSTALL_DIR}/"

echo "==> Creating Python virtual environment (reusing apt pygame for fast ARM install)..."
python3 -m venv --system-site-packages "${INSTALL_DIR}/.venv"
"${INSTALL_DIR}/.venv/bin/pip" install --no-cache-dir -c "${INSTALL_DIR}/requirements-pinned.txt" -e "${INSTALL_DIR}"

if [[ ! -f "${CONFIG_DIR}/config.yaml" ]]; then
  cp "${INSTALL_DIR}/config.example.yaml" "${CONFIG_DIR}/config.yaml"
  echo "==> Created default config at ${CONFIG_DIR}/config.yaml"
fi

echo "==> Installing read-only USB auto-mount helper and udev rules..."
install -m 0755 "${REPO_DIR}/deploy/scripts/usb-mount.sh" /usr/local/bin/pi-photo-frame-usb-mount.sh
install -m 0644 "${REPO_DIR}/deploy/udev/99-pi-photo-frame-usb.rules" /etc/udev/rules.d/99-pi-photo-frame-usb.rules
install -m 0644 "${REPO_DIR}/deploy/systemd/pi-photo-frame-usb@.service" /etc/systemd/system/pi-photo-frame-usb@.service

echo "==> Installing systemd services for user '${FRAME_USER}'..."
sed "s/^User=pi$/User=${FRAME_USER}/; s/^Group=pi$/Group=${FRAME_USER}/" \
  "${REPO_DIR}/deploy/systemd/pi-photo-frame.service" > /etc/systemd/system/pi-photo-frame.service
sed "s/^User=pi$/User=${FRAME_USER}/; s/^Group=pi$/Group=${FRAME_USER}/" \
  "${REPO_DIR}/deploy/systemd/pi-photo-frame-web.service" > /etc/systemd/system/pi-photo-frame-web.service

sed "s/^User=pi$/User=${FRAME_USER}/; s/^Group=pi$/Group=${FRAME_USER}/" \
  "${REPO_DIR}/deploy/systemd/pi-photo-frame-update-check.service" > /etc/systemd/system/pi-photo-frame-update-check.service
install -m 0644 "${REPO_DIR}/deploy/systemd/pi-photo-frame-update-check.timer" /etc/systemd/system/pi-photo-frame-update-check.timer

usermod -aG video,render,input "${FRAME_USER}" || true
chown -R "${FRAME_USER}:${FRAME_USER}" "${DATA_DIR}" "${CONFIG_DIR}" "${INSTALL_DIR}"

echo "==> Reloading udev and starting/restarting services..."
udevadm control --reload-rules
udevadm trigger --subsystem-match=block
systemctl daemon-reload
systemctl enable pi-photo-frame-web.service pi-photo-frame.service pi-photo-frame-update-check.timer
systemctl restart pi-photo-frame-web.service pi-photo-frame.service pi-photo-frame-update-check.timer

IP_ADDR="$(hostname -I | awk '{print $1}')"
echo ""
echo "=================================================================="
echo " Pi Photo Frame installed and running!"
echo "  - Web control panel & Google Photos Picker: http://${IP_ADDR:-photoframe.local}:8080"
echo "  - Config file:        ${CONFIG_DIR}/config.yaml"
echo "  - Local SD photos:    ${DATA_DIR}/local"
echo "  - USB auto-mount dir: ${USB_ROOT}"
echo "  - Logs:               journalctl -u pi-photo-frame -f"
echo "=================================================================="
