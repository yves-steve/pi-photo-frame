#!/usr/bin/env bash
# Safely mounts/unmounts USB flash drives and USB memory card readers read-only
# under /media/photoframe/<label-or-dev>. Read-only mounting prevents filesystem
# corruption if a drive is unplugged without ejecting.
set -euo pipefail

ACTION="${1:-}"
DEVNAME="${2:-}"
MOUNT_ROOT="/media/photoframe"

if [[ -z "${ACTION}" || -z "${DEVNAME}" ]]; then
  echo "Usage: $0 <add|remove> <devname>" >&2
  exit 1
fi

DEVPATH="/dev/${DEVNAME}"
MAP_DIR="/run/pi-photo-frame-mounts"
MAP_FILE="${MAP_DIR}/${DEVNAME}"
mkdir -p "${MOUNT_ROOT}" "${MAP_DIR}"

sanitize_label() {
  local raw="$1"
  local clean
  clean="$(echo "${raw}" | tr -cd 'A-Za-z0-9._-' | cut -c1-32)"
  echo "${clean:-${DEVNAME}}"
}

case "${ACTION}" in
  add)
    if [[ ! -b "${DEVPATH}" ]]; then
      exit 0
    fi
    # If the desktop/udisks2 already mounted this device (e.g. /media/<user>/<label>),
    # leave it mounted there so we don't duplicate or fight the desktop session.
    if findmnt -n -o TARGET "${DEVPATH}" >/dev/null 2>&1; then
      exit 0
    fi
    FSTYPE="$(blkid -o value -s TYPE "${DEVPATH}" 2>/dev/null || true)"
    LABEL="$(blkid -o value -s LABEL "${DEVPATH}" 2>/dev/null || true)"
    MOUNT_NAME="$(sanitize_label "${LABEL}")"
    MOUNT_POINT="${MOUNT_ROOT}/${MOUNT_NAME}"
    if [[ -d "${MOUNT_POINT}" ]] && mountpoint -q "${MOUNT_POINT}"; then
      MOUNT_POINT="${MOUNT_ROOT}/${MOUNT_NAME}-${DEVNAME}"
    fi
    mkdir -p "${MOUNT_POINT}"

    case "${FSTYPE}" in
      vfat|exfat|ntfs|ntfs3)
        mount -o ro,noatime,umask=022 "${DEVPATH}" "${MOUNT_POINT}"
        ;;
      ext2|ext3|ext4)
        mount -o ro,noatime,noload "${DEVPATH}" "${MOUNT_POINT}" || mount -o ro,noatime "${DEVPATH}" "${MOUNT_POINT}"
        ;;
      *)
        mount -o ro,noatime "${DEVPATH}" "${MOUNT_POINT}"
        ;;
    esac

    echo "${MOUNT_POINT}" > "${MAP_FILE}"
    ;;

  remove)
    if [[ -f "${MAP_FILE}" ]]; then
      MOUNT_POINT="$(cat "${MAP_FILE}")"
      rm -f "${MAP_FILE}"
      if [[ -n "${MOUNT_POINT}" ]]; then
        umount -l "${MOUNT_POINT}" 2>/dev/null || true
        rmdir "${MOUNT_POINT}" 2>/dev/null || true
      fi
    fi
    ;;

  *)
    echo "Unknown action: ${ACTION}" >&2
    exit 1
    ;;
esac
