# 🖼️ Raspberry Pi 4 Photo Frame (`pi-photo-frame`)

![Raspberry Pi 4](https://img.shields.io/badge/-Raspberry%20Pi%204-C51A4A?style=flat-square&logo=raspberry-pi&logoColor=white)
![Python](https://img.shields.io/badge/-Python%203.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![Google Photos Picker](https://img.shields.io/badge/-Google%20Photos%20Picker-4285F4?style=flat-square&logo=google-photos&logoColor=white)
![KMS/DRM](https://img.shields.io/badge/-Zero%20Desktop%20Bloat-2EA44F?style=flat-square)
![Read-Only USB](https://img.shields.io/badge/-Yank--Safe%20USB-FF9900?style=flat-square)

```text
  +----------------------------------------------------------+
  |  .----------------------------------------------------.  |
  |  |                    /\       _                      |  |
  |  |       /\          /  \    _( )_        *  .        |  |
  |  |      /  \    /\  /    \  (_   _)     .    *        |  |
  |  |     /    \  /  \/      \   (_)             .       |  |
  |  |  __/______\/____________\________________________  |  |
  |  |       "Teaching a Raspberry Pi to shuffle          |  |
  |  |        holiday snaps instead of Kubernetes."       |  |
  |  '----------------------------------------------------'  |
  +-------------------------+------+-------------------------+
                            |  Pi4 | <-- USB stick / SD / Wi-Fi
                            +------+
```

*Turning a Raspberry Pi 4 into a dead-simple, zero-bloat digital photo frame — because running a full desktop + 400 MB browser just to show a picture of a sunset felt a bit like using Terraform to turn on a lamp.* 💡

**Jump to:** [Quick Start](#1-quick-start) · [Wiring & Parts](#2-wiring-and-parts) · [Cloud Photos](#3-cloud-photos) · [Local Dev & Controls](#4-local-dev-and-controls) · [Troubleshooting](#5-troubleshooting)

### Highlights

| Feature | How it works |
| :--- | :--- |
| **USB & SD Cards** | Auto-mounted **read-only** (`/media/photoframe/<drive>`) so you can yank sticks out safely without corruption; local microSD folder also supported (`/var/lib/pi-photo-frame/local`). |
| **Shared Google Drive Folder** | Optional `rclone` 5-minute sync of a shared Google Drive folder — everyone in the household adds or removes photos from phone or PC browser, and the Pi mirrors changes automatically. |
| **Google Photos Picker** | Built-in mobile Web UI (`http://photoframe.local:8080`) using Google's official post-March-2025 `photospicker.mediaitems.readonly` API — pick on your phone, cached locally at 1080p. |
| **Zero Desktop Bloat** | Runs on **Raspberry Pi OS Lite (64-bit)** via SDL2 `kmsdrm` (~70 MB RAM), with JPEG DCT `draft` downscaling and blurred backdrops for smooth crossfades even on 48 MP photos. |
| **Smart Shuffle** | Non-repeating shuffle bag; newly plugged-in USB 3.0 drives mix into the queue within 5 seconds. |

---

## 1. Quick Start

### Flash the OS (Raspberry Pi Imager)
1. **Device:** `Raspberry Pi 4` · **OS:** `Raspberry Pi OS (other)` → **`Raspberry Pi OS Lite (64-bit)`** *(snappy ARM64 wheels incl. `pillow-heif` for iPhone `.heic`, zero desktop bloat)*.
2. **OS Customisation:**
   - **Hostname:** `photoframe` (exposes Web UI at `http://photoframe.local:8080`)
   - **User / Wi-Fi / Timezone:** e.g. `pi`, Wi-Fi credentials + country (`FI`), timezone (e.g. `Europe/Helsinki` for night sleep)
   - **Services:** Enable **SSH**
3. Write the microSD card, connect your display (`HDMI0` or 15-pin DSI), boot, and wait ~45 seconds.

### Deploy to the Pi 4 (Windows PowerShell)

```powershell
scp -r c:\Repos\pi-photo-frame pi@photoframe.local:~/
ssh pi@photoframe.local "cd ~/pi-photo-frame && sudo bash deploy/install.sh pi"
```

What `deploy/install.sh` sets up automatically:
- Installs SDL2/KMS, Pillow, and `exfatprogs` / `ntfs-3g` / `dosfstools` for Windows/Mac/camera drives.
- Installs into `/opt/pi-photo-frame/.venv` with default config at `/etc/pi-photo-frame/config.yaml`.
- Sets up read-only USB hot-plug (`udev` + [`pi-photo-frame-usb@.service`](deploy/systemd/pi-photo-frame-usb@.service)) and starts [`pi-photo-frame.service`](deploy/systemd/pi-photo-frame.service) (KMS slideshow) + [`pi-photo-frame-web.service`](deploy/systemd/pi-photo-frame-web.service) (Web UI on port `8080`).
- Enables [`pi-photo-frame-update-check.timer`](deploy/systemd/pi-photo-frame-update-check.timer) / [`pi-photo-frame-update-check.service`](deploy/systemd/pi-photo-frame-update-check.service) for weekly GitHub release checks (read-only banner; run `pi-photo-frame check-update` manually, or `git pull && sudo ./deploy/install.sh` to update and restart).

> **7" Touch Display 2 in landscape?** Edit `/etc/pi-photo-frame/config.yaml`, set `display: { rotation: 90 }`, and run `sudo systemctl restart pi-photo-frame`.

---

## 2. Wiring and Parts

**Do you need extra display cables?**
- **7" Official Touch Display 2 (DSI):** **No** — 15-pin ribbon, 5V GPIO jumper, and M2.5 screws come in the box. Only a small Phillips screwdriver is needed (zero soldering).
- **14"–15.6" HDMI Portable Monitor:** **Yes** — 1 Micro-HDMI video cable + screen PSU *(grab a 90° right-angle Micro-HDMI cable if wall-mounting)*.

### Option A: 7" Touch Display 2 (DSI Ribbon — recommended desk/bookshelf build)

```mermaid
flowchart LR
    PSU["Wall PSU (5V 3A)"] --> PI_PWR
    USB_EXT["USB Stick / SD Reader"] --> PI_USB

    subgraph PI["Raspberry Pi 4"]
        PI_PWR["USB-C Power"]
        PIN2["GPIO Pin 2 (5V) - Pin 4 covered by 3-pin plug"]
        PIN6["GPIO Pin 6 (GND)"]
        PI_DSI["DISPLAY / DSI (15-pin)"]
        PI_USB["USB 3.0 (Blue)"]
    end

    subgraph DISP["7-inch Touch Display 2 (Back)"]
        J1_5V["J1 Red (5V)"]
        J1_GND["J1 Black (GND)"]
        DISP_DSI["DSI Connector (Video + 5-pt Touch)"]
    end

    PIN2 ==>|"Red 5V jumper (included)"| J1_5V
    PIN6 ==>|"Black GND jumper (included)"| J1_GND
    PI_DSI ==>|"15-pin FFC Ribbon (included)"| DISP_DSI

    style PIN2 fill:#c62828,color:#fff,stroke:#8e0000
    style J1_5V fill:#c62828,color:#fff,stroke:#8e0000
    style PIN6 fill:#212121,color:#fff,stroke:#616161
    style J1_GND fill:#212121,color:#fff,stroke:#616161
```

> **30-second safety check:** Unplug the Pi 4 first. Flip the DSI latch gently before sliding in the ribbon, and double-check **Red = Pin 2 (5V)** and **Black = Pin 6 (GND)** (outer row, top-right when USB/Ethernet face down) — reversing 5V/GND lets the magic smoke out! 💨

### Option B: 14"–15.6" HDMI Monitor (`HDMI0` + screen PSU)

```mermaid
flowchart LR
    PI_PSU["Pi PSU (5V 3A)"] --> PI_PWR
    USB_EXT["USB Stick / SD Reader"] --> PI_USB
    SCR_PSU["Screen PSU (5V 2A-3A brick)"] --> SCR_PWR

    subgraph PI["Raspberry Pi 4"]
        PI_PWR["USB-C Power"]
        HDMI0["HDMI0 (closest to USB-C)"]
        HDMI1["HDMI1 (leave empty)"]
        PI_USB["USB 3.0 (Blue)"]
    end

    subgraph SCR["14-inch / 15.6-inch IPS Frame"]
        SCR_HDMI["HDMI / Mini-HDMI Input"]
        SCR_PWR["USB-C Power Input"]
    end

    HDMI0 ==>|"Micro-HDMI to HDMI or Mini-HDMI (~8 EUR)"| SCR_HDMI

    style HDMI1 stroke-dasharray: 5 5
```

### Parts List & Budget (7" Touch Display 2 Setup)

| Part | Model / Notes | Where to Buy (FI / Nordic / EU) | Est. Price |
| :--- | :--- | :--- | :--- |
| **Compute** | **Raspberry Pi 4** *(already owned)* | — | **0 €** |
| **Display (7" Touch)** | **Raspberry Pi Touch Display 2 (7")** (`SC1635`) — includes DSI ribbon, power jumper & M2.5 screws | Partco.fi (~65 €), Verkkokauppa.com (~84 €), Electrokit.com, The Pi Hut | **65 – 84 €** |
| **Stand / Enclosure** | [**OneNineDesign Enclosure for Touch Display 2 (7")**](https://thepihut.com/products/enclosure-for-raspberry-pi-touch-display-2-7) — fits **Pi 4 & Pi 5**, landscape/portrait, removable back | The Pi Hut (£9.90 + shipping; EU VAT via IOSS under €150) | **~12 €** *(+ shipping)* |
| **Power Supply** | **Official Raspberry Pi 5V 3A USB-C PSU** *(skip if owned)* | Partco.fi / Verkkokauppa.com / Electrokit.com | **~10 – 13 €** |
| **Storage** | **32 GB+ A1/A2 microSD card** (OS + cache + local photos) | Verkkokauppa.com / Jimm's.fi / Proshop.fi | **~8 – 12 €** |
| **Optional: Card Reader** | **USB 3.0 SD / microSD reader** (camera cards) | Any electronics shop | **~8 – 12 €** |
| **Optional: USB Extender** | **15–25 cm USB-A extension** (swap sticks without opening the back) | Partco.fi / Verkkokauppa.com | **~4 – 6 €** |
| **Estimated Total** | *(Display + Stand + SD card, assuming Pi 4 & PSU owned)* | | **~85 – 115 €** |

> **Case watch-out:** Ensure any case explicitly lists **Pi 4 + Touch Display 2 (7")**. Older v1 cases don't fit, and some Display 2 cases (e.g. Waveshare `41032817`) are **Pi 5 only**.

<details>
<summary><strong>Alternative larger non-touch HDMI screens (14"–15.6", Finland &amp; Nordics)</strong></summary>

*(Note: the 10.1" Touch Display 2 `SC2005` is **Pi 5 only** and will not work on Pi 4.)*

| Option | Screen & Specs | Pi 4 Cables & Power | Retailers | Approx. Price | Best For |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Verbatim PM-14** (`49590`) | **14" FHD** (1920×1080) IPS | Full-size HDMI → buy **Micro-HDMI to HDMI** (`HDMI0`). PSU included. | Jimm's.fi, Proshop.fi | ~**121 €** (+ ~8 € cable) | Cleanest shelf/wall frame |
| **Denver PMO-15604** | **15.6" FHD** (1920×1080) IPS | Mini-HDMI → buy **Micro-HDMI to Mini-HDMI** + separate 5V/2A–3A USB-C brick | Proshop.fi | ~**70 – 99 €** (+ cable) | Lowest-cost large frame |
| **Official RPi Monitor (15.6")** (`SC1228`) | **15.6" FHD** IPS, kickstand + VESA 100×100 | Full-size HDMI → buy **Micro-HDMI to HDMI** (`HDMI0`). Runs off Pi USB-A at 60% brightness, or 5V/3A PSU for 100%. | Partco.fi, Electrokit.com | ~**135 €** (+ ~8 € cable) | Official VESA-ready frame |

</details>

---

## 3. Cloud Photos

### Option A: Shared Google Drive Folder *(Recommended for Family Sharing)*

Share one private Google Drive folder (e.g. `PhotoFrame`) with your household. Anyone you invite can add or remove photos from their phone or PC browser, and the Pi mirrors that folder automatically every 5 minutes.

- **Add photos:** Upload into `PhotoFrame` via the Google Drive app (or **Share → Drive** from Apple/Google Photos) or [drive.google.com](https://drive.google.com).
- **Remove photos:** Delete them from `PhotoFrame` — the Pi removes them automatically on the next sync.

<details>
<summary><strong>One-time setup (~3 minutes)</strong></summary>

1. **Create & share the folder:** In [Google Drive](https://drive.google.com), create a folder named `PhotoFrame`, keep **General access** set to **Restricted**, and share it with household members as **Editor**.
2. **Connect `rclone` (read-only):** SSH to your Pi with port `53682` forwarded so your PC browser can sign in:
   ```powershell
   ssh -L 53682:127.0.0.1:53682 <pi-user>@photoframe.local
   ```
   On the Pi, run `rclone config` (without `sudo`) and choose:
   - `n` → name: `gdrive` → storage: `drive`
   - `client_id` / `client_secret`: press Enter
   - **Scope:** **`2`** (`drive.readonly` — read-only; the Pi can never modify your Drive)
   - `service_account_file`: Enter · advanced config: `n`
   - **Auto config:** **`y`** → open the printed `http://127.0.0.1:53682/...` link in your PC browser and click **Allow**
   - Shared Drive: `n` → keep remote: `y` → quit: `q`
3. **Lock down token, point to `PhotoFrame`, and enable sync:**
   ```bash
   chmod 600 ~/.config/rclone/rclone.conf
   sed -i 's|^GDRIVE_REMOTE=.*|GDRIVE_REMOTE="gdrive:PhotoFrame"|' /etc/pi-photo-frame/gdrive-sync.conf
   /usr/local/bin/pi-photo-frame-gdrive-sync.sh
   sudo systemctl enable --now pi-photo-frame-gdrive-sync.timer
   ```
   *(Syncs into `/var/lib/pi-photo-frame/local/gdrive` without touching other local photos. Check logs anytime with `journalctl -u pi-photo-frame-gdrive-sync -n 20 --no-pager`.)*

</details>

### Option B: Google Photos Picker *(Single Account)*

Uses Google's post-March-2025 **Photos Picker API (`photospicker.mediaitems.readonly`)** for one-off imports from a single Google account:

1. Open **`http://photoframe.local:8080`** (or scan the QR code shown on the frame).
2. *(One-time)* In the **Google Photos Picker** card: tap **1. Generate Google Sign-In Link**, approve access, and paste the redirected `http://localhost:8085/?code=...` URL into **2. Save Token**.
3. Tap **Import from Google Photos** → **Open Google Photos Picker**, select photos, and tap **Done**.

<details>
<summary><strong>One-time Google Cloud Console setup (~5 minutes)</strong></summary>

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project (e.g. `pi-photo-frame`).
2. Go to **APIs & Services → Library**, enable **Google Photos Picker API** (`photospicker.googleapis.com`) *(not the legacy Library API)*.
3. Go to **Google Auth Platform → Get Started**:
   - **App name:** `Pi Photo Frame` · **Audience:** **External** (keep in **Testing** and add your Gmail under **Test users**).
   - **Data Access → Scopes:** manually add `https://www.googleapis.com/auth/photospicker.mediaitems.readonly`.
4. Go to **Google Auth Platform → Clients → Create client** (**Desktop app**), download the JSON, and copy it to `/etc/pi-photo-frame/client_secret.json`:

```powershell
C:\Windows\System32\OpenSSH\scp.exe "$env:USERPROFILE\Downloads\client_secret_*.json" <pi-user>@photoframe.local:/tmp/client_secret.json
ssh <pi-user>@photoframe.local "sudo mv /tmp/client_secret.json /etc/pi-photo-frame/client_secret.json && sudo chown <pi-user>:<pi-user> /etc/pi-photo-frame/client_secret.json && sudo chmod 600 /etc/pi-photo-frame/client_secret.json && sudo systemctl restart pi-photo-frame-web"
```

</details>

---

## 4. Local Dev and Controls

Preview and test on Windows before deploying to the Pi:

```powershell
cd c:\Repos\pi-photo-frame
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest

Copy-Item config.example.yaml config.yaml
# Point config.yaml paths to local folders (e.g. ./local_data/usb, ./local_data/local, ./local_data/google, ./local_data/state)

pi-photo-frame run --windowed   # 960x540 preview window
pi-photo-frame web              # Mobile Web UI at http://localhost:8080 (second terminal)
```

### Keyboard & Touch Controls

| Action | Input |
| :--- | :--- |
| Next photo | `Right Arrow` · `Space` · Tap right side |
| Previous photo | `Left Arrow` · Tap left side |
| Pause / Resume | `P` |
| Reshuffle | `R` |
| Quit preview | `Q` · `Esc` |

<details>
<summary><strong>Unit Test Suite (<code>tests/</code>)</strong></summary>

- [`test_control.py`](tests/test_control.py): `ControlBridge` JSON IPC round-trips and active-hours schedule windows.
- [`test_google_photos.py`](tests/test_google_photos.py): Picker session polling, Bearer downloads, pagination, and deduplication.
- [`test_imaging.py`](tests/test_imaging.py): EXIF orientation, `blur`/`contain`/`cover` framing, rotation, and QR onboarding rendering.
- [`test_sources.py`](tests/test_sources.py): USB/local/Google Photos scanning, ignored OS files, and `ShufflePlaylist` cycles/hot-plugging.
- [`test_updater.py`](tests/test_updater.py): Semver comparison, cached update re-evaluation, and concurrent cache writes.
- [`test_web.py`](tests/test_web.py): Flask control routes, CSRF origin checks, and update banner rendering.

</details>

---

## 5. Troubleshooting

*Every fix below was earned on real Raspberry Pi 4 hardware.*

<details>
<summary><strong>USB drive or USB-to-SATA SSD isn't showing up</strong></summary>

Run these diagnostics on the Pi with the drive plugged in:
```bash
lsblk -f
/opt/pi-photo-frame/.venv/bin/pi-photo-frame scan
udevadm info --query=property --name=/dev/sda1 2>/dev/null | grep -E "ID_BUS|ID_FS_|SYSTEMD_WANTS"
journalctl -u "pi-photo-frame-usb@*" -n 30 --no-pager
```
- **USB-to-SATA SSD reports `ID_BUS=ata`:** [99-pi-photo-frame-usb.rules](deploy/udev/99-pi-photo-frame-usb.rules) matches `SUBSYSTEMS=="usb"` to handle bridge chips. Re-run `sudo bash deploy/install.sh $USER` if updating an older copy.
- **Pi OS with Desktop (`udisks2`):** `auto_detect_desktop_mounts: true` in `/etc/pi-photo-frame/config.yaml` scans `/media/<user>` and `/run/media/<user>`. Add custom paths to `extra_usb_mount_roots:` and restart both services.
- **Hidden files / formats:** macOS `._*` and `System Volume Information` are ignored. Supported: `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, `.gif` (plus `.heic`/`.heif` with `pillow-heif`).
- **Spinning 2.5" HDDs:** Can brown out a weak PSU — use an official **5V 3A USB-C PSU** or a powered USB hub / flash drive / SSD.

</details>

<details>
<summary><strong>Web dashboard works, but the screen stays blank or shows the Desktop</strong></summary>

- **Night sleep schedule:** The default `/etc/pi-photo-frame/config.yaml` sets `active_start: "07:00"` and `active_end: "23:00"`. If the Pi's clock (`date`) is outside that window, the screen intentionally stays pure black. To run 24/7, set `active_start: null` and `active_end: null` and run `sudo systemctl restart pi-photo-frame`.
- **HDMI monitor:** Confirm you're plugged into **`HDMI0`** (closest to USB-C power), not `HDMI1`.
- **Installed Pi OS Desktop instead of Lite (Pi boots to Desktop):** Wayland/X11 holds the display lock, blocking `pi-photo-frame.service` (`SDL_VIDEODRIVER=kmsdrm`). Pick one of these options:
  - **Option A — Recommended (switch to Console boot):** Disable the desktop on boot so `kmsdrm` owns the screen directly (~70 MB RAM):
    ```bash
    sudo systemctl set-default multi-user.target
    sudo reboot
    ```
    *(To switch back to the Desktop later: `sudo systemctl set-default graphical.target && sudo reboot`, or toggle via `sudo raspi-config` → **System Options** → **Boot / Auto Login**.)*
  - **Option B — Keep the Desktop running:** If you need the Pi Desktop on screen, disable the headless `kmsdrm` service and launch the slideshow inside your logged-in Desktop session instead:
    ```bash
    sudo systemctl disable --now pi-photo-frame.service
    # Then run inside your Desktop terminal or ~/.config/autostart/*.desktop:
    /opt/pi-photo-frame/.venv/bin/pi-photo-frame run
    ```
- Inspect slideshow logs anytime: `journalctl -u pi-photo-frame -n 40 --no-pager`.

</details>

<details>
<summary><strong>Photos are sideways or upside-down on the 7" Touch Display 2</strong></summary>

The 7" Touch Display 2 is native portrait (`720×1280`). Set `display.rotation` in `/etc/pi-photo-frame/config.yaml`:
- **Landscape:** `90` (or `270` if inverted in your stand)
- **Portrait:** `0` (or `180`)

Then run `sudo systemctl restart pi-photo-frame`.

</details>

<details>
<summary><strong>Google Photos Picker OAuth quirks</strong></summary>

- **`Error 403: access_denied`:** Add your Gmail under **Google Auth Platform → Audience → Test users**.
- **`http://localhost:8085/?code=...` "can't be reached":** Completely normal — copy the full URL from your browser address bar and paste it into **2. Save Token** on `http://<pi-ip>:8080`.
- **Asked to reconnect after 7 days:** Google Cloud apps in **Testing** expire refresh tokens after 7 days. Cached photos stay shuffling forever; just re-run the 2-click sign-in link whenever you want to import new ones.

</details>

<details>
<summary><strong>Wi-Fi doesn't reconnect after reboot (WPA3 / netplan)</strong></summary>

Raspberry Pi Imager creates Wi-Fi profiles with `key-management: "psk"` (WPA2). If your router broadcasts **WPA3 only** (`nmcli dev wifi list` shows `WPA3`), NetworkManager won't auto-connect on boot even though `nmcli connection up` works manually.

Switch the saved profile to `sae` (WPA3) and verify autoconnect before unplugging Ethernet:
```bash
nmcli connection show
sudo nmcli connection modify "<wifi-profile-name>" wifi-sec.key-mgmt sae
sudo systemctl restart NetworkManager && sleep 10 && nmcli device status
```
*(If `rfkill list` shows Wi-Fi `Soft blocked: yes`, run `sudo raspi-config nonint do_wifi_country <CC> && sudo rfkill unblock wifi` first. Check active interfaces/IPs anytime with `ip -4 -brief addr`.)*

</details>

<details>
<summary><strong>Windows deployment tips (1Password SSH, CRLF scripts, Git Bash <code>tar</code>, reflashed SD)</strong></summary>

- **1Password SSH Agent & custom vaults:** Git Bash's `/usr/bin/scp` can't talk to 1Password's Windows agent — use `C:\Windows\System32\OpenSSH\scp.exe` (with **1Password → Settings → Developer → Use the SSH agent** enabled). If your key lives outside the `Private` vault, add a `[[ssh-keys]]` entry to `%LOCALAPPDATA%\1Password\config\ssh\agent.toml` and verify with `ssh-add -L`. If `ssh-add -L` reports `The agent has no identities.` while 1Password is unlocked, disable Windows' built-in `ssh-agent` in an Administrator PowerShell (`Stop-Service ssh-agent; Set-Service ssh-agent -StartupType Disabled`) and restart 1Password.
- **`Permission denied (publickey)` on first connect:** If you don't have a monitor/keyboard attached, open **Raspberry Pi Connect** (`connect.raspberrypi.com`) in your browser for a remote shell and append your `ssh-add -L` public key to `~/.ssh/authorized_keys` (`mkdir -p ~/.ssh && chmod 700 ~/.ssh` and `chmod 600 ~/.ssh/authorized_keys`).
- **`deploy/install.sh: line 4: set: pipefail: invalid option name`:** Files checked out on Windows may have `CRLF` line endings. Strip `\r` on the Pi before running the installer:
  ```bash
  find deploy -type f -exec sed -i 's/\r$//' {} +
  ```
- **GNU `tar` error `Cannot connect to C: resolve failed`:** Use a relative filename (`-czf pi-photo-frame.tar.gz`) instead of a `C:\...` path.
- **Reflashed SD `REMOTE HOST IDENTIFICATION HAS CHANGED`:** Run `ssh-keygen -R photoframe.local` (or `<pi-ip>`).

</details>
