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

It shuffles photos seamlessly from all three sources at once:
1. **USB flash drives** — auto-mounted **read-only** on plug-in (`/media/photoframe/<drive>`), so you can yank the stick out like it's 2004 without corrupting a single byte.
2. **Memory cards** — either popped into a USB SD/microSD card reader (auto-mounted identically to USB drives) or dropped into the Pi's own microSD folder (`/var/lib/pi-photo-frame/local`).
3. **Google Photos (Official Picker API)** — built-in phone-friendly web panel (`http://photoframe.local:8080`) using Google's official `photospicker.mediaitems.readonly` API (post-March-2025 compliant). Tap **Import from Google Photos**, pick photos or open an album on your phone, and the Pi downloads, caches, and shuffles them locally.

### Why it runs smoothly on a Pi 4
- Runs on **Raspberry Pi OS Lite (64-bit, no desktop environment)** using SDL2's direct `kmsdrm` video driver (~70 MB RAM, fast boot, zero desktop clutter).
- Uses JPEG DCT downscaling (`draft`) and downscaled Gaussian blur backdrops for silky crossfades even on 48 MP phone photos.
- Uses the Pi 4's **blue USB 3.0 ports** for instant scanning of packed USB sticks and camera SD cards.
- **Non-repeating shuffle bag:** every photo gets its moment on screen before anything repeats, and newly plugged-in USB drives mix straight into the queue within 5 seconds.

---

## 1. Cables & Wiring Diagrams (Pi 4 <-> LCD Frame)

Short answer to **"Do I need extra cables between the Pi 4 and the LCD?"**
- **7" Official Touch Display 2 (DSI):** **No!** Both the 15-pin flat ribbon cable and the 5V GPIO power jumper come in the box. *(One wall plug to rule them all.)*
- **14"–15.6" HDMI Portable Monitor:** **Yes — 1 video cable** (Micro-HDMI to HDMI or Micro-HDMI to Mini-HDMI) **+ 1 power brick** for the screen. *(Bonus tip: grab a **90° right-angle Micro-HDMI cable** if wall-mounting so the cable behind the frame doesn't look like a tortured pretzel.)*

### Option A: 7" Touch Display 2 (DSI Ribbon — zero extra cables, zero soldering!)

*Tools needed:* **One small Phillips screwdriver** (for the 4× M2.5 mounting screws included in the box). Leave the soldering iron in the drawer!

```text
  +-------------------------------+         +-------------------------------+
  |        RASPBERRY PI 4         |         |   7" TOUCH DISPLAY 2 (BACK)   |
  |                               |         |                               |
  |  [USB-C 5V 3A] <== Wall PSU   |         |                               |
  |                               |         |                               |
  |  [GPIO Header - outer column] |         |                               |
  |    Pin 2 (5V)  o==============+=========+===> o Red  (5V)  [J1 Power]   |
  |    Pin 4 (5V)  . (covered by 3-pin plug)|                               |
  |    Pin 6 (GND) o==============+=========+===> o Blk  (GND) (included!)  |
  |                               |         |                               |
  |  [DISPLAY / DSI 15-pin]       |         |                               |
  |    +-------------------+      |         |      +-------------------+    |
  |    |===================|======+=========+======|===================|    |
  |    +-------------------+  15-pin FFC Ribbon    +-------------------+    |
  |                           (included in box!)     (video + 5-pt touch)   |
  |                               |         |                               |
  |  [USB 3.0 Blue] <== USB stick / SD reader                               |
  +-------------------------------+         +-------------------------------+
```
> **Important 30-second safety check:** Unplug the Pi 4 before connecting cables. Gently flip the little plastic latch on the DSI slot before sliding in the ribbon, and double-check **Red = Pin 2 (5V)** and **Black = Pin 6 (GND)** (outer row, top-right corner when USB/Ethernet ports face down) — reversing 5V/GND can let the magic smoke out! 💨

### Option B: 14"–15.6" HDMI LCD Monitor (Micro-HDMI `HDMI0` + screen power)

```text
  +-------------------------------+         +-------------------------------+
  |        RASPBERRY PI 4         |         |     14" / 15.6" IPS FRAME     |
  |                               |         |                               |
  |  [USB-C 5V 3A] <== Pi PSU     |         |  [USB-C Power] <== Screen PSU |
  |                               |         |   (use its own 5V/2A-3A brick)|
  |  [HDMI0] (closest to USB-C!)  |         |                               |
  |    +-------+                  |         |                  +--------+   |
  |    |Micro-D|==================+=========+==================|  HDMI  |   |
  |    +-------+   Micro-HDMI --> HDMI cable (buy ~8 EUR)      +--------+   |
  |                (or Micro-HDMI --> Mini-HDMI for Denver)                 |
  |  [HDMI1] <--- leave empty! (Unless you enjoy debugging black screens)   |
  |                               |         |                               |
  |  [USB 3.0 Blue] <== USB stick / SD reader                               |
  +-------------------------------+         +-------------------------------+
```

---

## 2. Build Parts List & Budget (7" Touch Display 2 Desk/Bookshelf Setup)

Assuming you already own the **Raspberry Pi 4**, here is the complete parts list and budget for a clean, freestanding desk or bookshelf photo frame (zero soldering, zero extra display cables):

| Part | Model / Notes | Where to Buy (FI / Nordic / EU-friendly) | Est. Price |
| :--- | :--- | :--- | :--- |
| **Compute** | **Raspberry Pi 4** *(already owned)* | — | **0 €** |
| **Display (7" Touch)** | **Raspberry Pi Touch Display 2 (7")** (`SC1635`) — includes 15-pin DSI ribbon, GPIO power jumper & M2.5 screws | **Partco.fi** (~65.47 €), **Verkkokauppa.com** (~83.99 €), **Electrokit.com**, **The Pi Hut** | **65 – 84 €** |
| **Desk / Bookshelf Stand** | **OneNineDesign Enclosure for Raspberry Pi Touch Display 2 (7")** — verified compatible with **Pi 4 & Pi 5**, supports **landscape & portrait**, removable back cover for port access ([The Pi Hut](https://thepihut.com/products/enclosure-for-raspberry-pi-touch-display-2-7)) | **The Pi Hut** (£9.90 + shipping; collects EU VAT via IOSS under €150 — verify checkout total) | **~12 €** *(+ shipping)* |
| **Power Supply** | **Official Raspberry Pi 5V 3A USB-C PSU** *(skip if you already have one for your Pi 4)* | Partco.fi / Verkkokauppa.com / Electrokit.com | **~10 – 13 €** *(0 € if owned)* |
| **Storage** | **32 GB+ A1/A2 microSD card** (OS + Google Photos cache + local photos) | Verkkokauppa.com / Jimm's.fi / Proshop.fi | **~8 – 12 €** |
| **Optional: Card Reader** | **USB 3.0 SD / microSD card reader** (for hot-plugging camera cards) | Any electronics shop | **~8 – 12 €** |
| **Optional: USB Extender** | **Short 15–25 cm USB-A extension cable** (handy to route a USB port outside the enclosure for quick thumb-drive swaps without opening the back cover) | Partco.fi / Verkkokauppa.com | **~4 – 6 €** |
| **Estimated Total** | *(Display + Stand + SD card, assuming Pi 4 & PSU owned)* | | **~85 – 115 €** *(+ shipping)* |

> **Compatibility watch-out when buying a case:** Make sure any enclosure explicitly lists **Raspberry Pi 4 + Touch Display 2 (7")**. Older v1 7" screen cases do *not* fit Display 2, and some Display 2 enclosures (such as Waveshare's `41032817` at Electrokit) are **Pi 5 only**. The OneNineDesign enclosure above explicitly supports **both Pi 4 and Pi 5** — handy if you ever drop a Pi 5 in later!

### Alternative Larger Non-Touch HDMI Screens (Finland & Nordics)

If you ever repurpose the project for a larger wall/living-room frame (non-touch IPS, requires a **Micro-HDMI to HDMI** cable on `HDMI0` — note the **10.1" Touch Display 2 (`SC2005`)** is **Pi 5 only** and will not work on Pi 4):

| Option | Screen & Specs | Pi 4 Cables & Power | Finnish / Nordic Retailers | Approx. Price (verify live stock) | Best For |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Verbatim PM-14** (`49590`) | **14" Full HD** (1920×1080) IPS | **Full-size HDMI** on monitor -> buy a **Micro-HDMI to HDMI cable** (`HDMI0`). Screen PSU included. | **Jimm's.fi**, **Proshop.fi** | ~**121 €** (+ ~8 € cable) | Cleanest shelf/wall frame; full-size HDMI on monitor |
| **Denver PMO-15604** | **15.6" Full HD** (1920×1080) IPS | **Mini-HDMI** on monitor -> buy a **Micro-HDMI to Mini-HDMI cable** (or adapter + included cable) + separate 5V/2A–3A USB-C brick | **Proshop.fi** | ~**70 – 99 €** (+ cable) | Lowest-cost large-screen frame |
| **Official Raspberry Pi Monitor (15.6")** (`SC1228`) | **15.6" Full HD** (1920×1080) IPS, built-in kickstand + VESA 100×100 | **Full-size HDMI** on monitor -> buy a **Micro-HDMI to HDMI cable** (`HDMI0`). Runs off Pi 4 USB-A at 60% brightness, or separate 5V/3A USB-C PSU for 100%. | **Partco.fi**, **Electrokit.com** | ~**135 €** (+ ~8 € cable) | Official VESA-ready frame with integrated stand |

---

## 3. Recommended OS Setup (Raspberry Pi Imager)

Flash a microSD card using the official **Raspberry Pi Imager**:
1. **Raspberry Pi Device:** `Raspberry Pi 4`
2. **Operating System:** `Raspberry Pi OS (other)` -> **`Raspberry Pi OS Lite (64-bit)`**
   - *Why 64-bit Lite?* On a Pi 4 (2–8 GB RAM), 64-bit Lite is snappy, has prebuilt ARM64 Python wheels (including `pillow-heif` for iPhone `.heic` photos), and skips the desktop bloat.
3. Click **Edit Settings** (OS Customisation):
   - **Hostname:** `photoframe` (makes the web UI reachable at `http://photoframe.local:8080`)
   - **Username & Password:** e.g. `pi` and a strong password
   - **Configure wireless LAN:** your Wi-Fi SSID, password, and country (`FI` / your Nordic country)
   - **Locale / Timezone:** e.g. `Europe/Helsinki` (so night sleep actually happens at night, not at lunchtime)
   - **Services tab:** Enable **SSH** (password or SSH key)
4. Write the SD card, insert it into the Pi 4, connect your display (`HDMI0` or 15-pin DSI), power on, and wait ~45 seconds for first boot.

---

## 4. Deploy to Your Raspberry Pi 4

From your Windows PC (PowerShell), copy this project to the Pi and run the one-command installer:

```powershell
scp -r c:\Repos\pi-photo-frame pi@photoframe.local:~/
ssh pi@photoframe.local "cd ~/pi-photo-frame && sudo bash deploy/install.sh pi"
```

What `deploy/install.sh` sets up automatically:
- Installs SDL2/KMS, Pillow image libraries, and `exfatprogs` / `ntfs-3g` / `dosfstools` so Windows/Mac/camera USB sticks and SD cards mount without complaining.
- Installs the package into `/opt/pi-photo-frame/.venv` and copies default config to `/etc/pi-photo-frame/config.yaml`.
- Installs read-only USB hot-plug auto-mount (`udev` + [`pi-photo-frame-usb@.service`](deploy/systemd/pi-photo-frame-usb@.service)).
- Enables and starts two auto-restarting services:
  - [`pi-photo-frame.service`](deploy/systemd/pi-photo-frame.service) (fullscreen KMS/DRM slideshow)
  - [`pi-photo-frame-web.service`](deploy/systemd/pi-photo-frame-web.service) (mobile Web UI & Google Photos Picker on port `8080`)
- Enables [`pi-photo-frame-update-check.timer`](deploy/systemd/pi-photo-frame-update-check.timer) (running [`pi-photo-frame-update-check.service`](deploy/systemd/pi-photo-frame-update-check.service)), which weekly checks GitHub for a newer release and shows an "Update available" card in the web UI. It never installs anything; to update, run `git pull && sudo ./deploy/install.sh` (the installer automatically restarts both services so the new code takes effect). Run a check manually with `pi-photo-frame check-update`.

If you use the **7" Raspberry Pi Touch Display 2** in landscape orientation, edit `/etc/pi-photo-frame/config.yaml` and set:

```yaml
display:
  rotation: 90
```

Then restart the slideshow:

```bash
sudo systemctl restart pi-photo-frame
```

---

## 5. Connect Google Photos (Official Picker API)

*Quick history lesson nobody asked for:* In March 2025, Google retired the old `photoslibrary.readonly` scope, breaking every "silently sync my whole album" photo-frame script overnight. This project uses the official **Google Photos Picker API (`photospicker.mediaitems.readonly`)** so it actually works without throwing `403 PERMISSION_DENIED` tantrums.

### One-time Google Cloud Console setup (~5 minutes)
1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a project (e.g., `pi-photo-frame`).
2. Open **APIs & Services -> Library**, search for **Google Photos Picker API** (`photospicker.googleapis.com`), and click **Enable**. *(Make sure it's **Picker API**, not the legacy Library API.)*
3. Open **Google Auth Platform** (formerly *OAuth consent screen*) -> **Get Started**:
   - **App name:** `Pi Photo Frame`, **Audience:** **External**
   - In **Audience**, keep Publishing status as **Testing** and add your own Google account under **Test users**.
   - In **Data Access -> Add or remove scopes**, manually add `https://www.googleapis.com/auth/photospicker.mediaitems.readonly` and save.
4. Open **Google Auth Platform -> Clients** (or **APIs & Services -> Credentials**) -> **Create client**:
   - Application type: **Desktop app** (name: `Pi Photo Frame`)
   - Download the JSON file and copy it to the Pi as `/etc/pi-photo-frame/client_secret.json`:

```powershell
C:\Windows\System32\OpenSSH\scp.exe "$env:USERPROFILE\Downloads\client_secret_*.json" <pi-user>@photoframe.local:/tmp/client_secret.json
ssh <pi-user>@photoframe.local "sudo mv /tmp/client_secret.json /etc/pi-photo-frame/client_secret.json && sudo chown <pi-user>:<pi-user> /etc/pi-photo-frame/client_secret.json && sudo chmod 600 /etc/pi-photo-frame/client_secret.json && sudo systemctl restart pi-photo-frame-web"
```

### Authorize & import photos from your phone
1. Open **`http://photoframe.local:8080`** (or scan the QR code shown on the frame) from your phone or laptop.
2. In the **Google Photos Picker** card:
   - Click **1. Generate Google Sign-In Link**, approve access in Google, then paste the redirected `http://localhost:8085/?code=...` URL back into **2. Save Token**. *(One-time step — the Pi keeps a refresh token.)*
3. Anytime you want to add photos from Google Photos:
   - Tap **Import from Google Photos** -> tap **Open Google Photos Picker** (or scan the QR code).
   - Pick individual photos or open an album and select them, then tap **Done**.
   - Within seconds, the Pi downloads the photos (pre-scaled to 1080p so your SD card lives a long, happy life) and shuffles them straight into the frame!

---

## 6. Test Locally on Windows Today (Before Your Display Arrives)

Because testing in production is fun until the living room wall is just a black rectangle:

```powershell
cd c:\Repos\pi-photo-frame
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# Run unit tests
pytest

# Create a quick local test config pointing to local folders
Copy-Item config.example.yaml config.yaml
# Edit config.yaml paths to e.g. ./local_data/usb, ./local_data/local, ./local_data/google, ./local_data/state

# Start the slideshow in a 960x540 preview window
pi-photo-frame run --windowed

# In a second terminal, start the mobile control panel at http://localhost:8080
pi-photo-frame web
```

### Unit Test Suite ([tests/](tests))

- [`test_control.py`](tests/test_control.py): `ControlBridge` JSON IPC round-trips and active-hours schedule windows.
- [`test_google_photos.py`](tests/test_google_photos.py): Google Photos Picker session polling, Bearer downloads, pagination, and deduplication.
- [`test_imaging.py`](tests/test_imaging.py): EXIF orientation, `blur`/`contain`/`cover` framing, rotation, and QR onboarding rendering.
- [`test_sources.py`](tests/test_sources.py): USB/local/Google Photos scanning, ignored OS files, and `ShufflePlaylist` cycles/hot-plugging.
- [`test_updater.py`](tests/test_updater.py): Semver comparison, cached update re-evaluation, and concurrent cache writes.
- [`test_web.py`](tests/test_web.py): Flask control routes, CSRF origin checks, and update banner rendering.

### Keyboard / Touch controls on the slideshow
- `Right Arrow` / `Space` / Tap right side: Next photo
- `Left Arrow` / Tap left side: Previous photo
- `P`: Pause / Resume
- `R`: Reshuffle
- `Q` / `Esc`: Quit preview

---

## 7. Troubleshooting & Real-World Gotchas 🔧

*Every item below was earned the honest way — by testing on real Raspberry Pi 4 hardware first.*

### 1. USB drive or USB-to-SATA SSD isn't showing up
Run these four lines on the Pi with your drive plugged in:

```bash
lsblk -f
/opt/pi-photo-frame/.venv/bin/pi-photo-frame scan
udevadm info --query=property --name=/dev/sda1 2>/dev/null | grep -E "ID_BUS|ID_FS_|SYSTEMD_WANTS"
journalctl -u "pi-photo-frame-usb@*" -n 30 --no-pager
```

Common causes & fixes:
- **USB-to-SATA SSD enclosures report `ID_BUS=ata` instead of `usb`:** Our [99-pi-photo-frame-usb.rules](deploy/udev/99-pi-photo-frame-usb.rules) matches `SUBSYSTEMS=="usb"` specifically to handle these bridge chips. If you edited an older copy, re-run `sudo bash deploy/install.sh $USER`.
- **Running Raspberry Pi OS with Desktop (`udisks2`):** The desktop auto-mounts drives under `/media/<username>/<label>` instead of `/media/photoframe/`. `auto_detect_desktop_mounts: true` in `/etc/pi-photo-frame/config.yaml` scans `/media/<user>` and `/run/media/<user>` automatically. If your OS mounts drives somewhere else (like `/mnt/photos`), add that folder to `extra_usb_mount_roots:` in `/etc/pi-photo-frame/config.yaml` and restart both services.
- **Hidden files / unsupported formats:** macOS `._*` sidecar files and Windows `System Volume Information` folders are intentionally ignored. Supported formats: `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, `.gif` (and `.heic`/`.heif` if `pillow-heif` is installed).
- **Power-hungry spinning HDDs:** A bus-powered 2.5" HDD can brown out a Pi 4 if the PSU is weak — use an official **5V 3A USB-C PSU** (or a powered USB hub / flash drive / SSD).

### 2. Web dashboard works, but the screen stays blank or shows the Desktop
- **HDMI monitor on Pi 4:** Make sure you plugged into **`HDMI0`** (the Micro-HDMI port **closest to the USB-C power port**), not `HDMI1`.
- **Installed Raspberry Pi OS with Desktop instead of Lite:** The Wayland/X11 desktop owns the DRM display, so the headless `kmsdrm` slideshow service can't grab the screen. Fix in 5 seconds:
  ```bash
  sudo raspi-config
  # System Options -> Boot / Auto Login -> Console (text console) -> Reboot
  ```
- Check slideshow logs anytime with `journalctl -u pi-photo-frame -n 40 --no-pager`.

### 3. Photos are sideways or upside-down on the 7" Touch Display 2
The 7" Touch Display 2 is native portrait (`720×1280`). Edit `/etc/pi-photo-frame/config.yaml`:
- Landscape: try `rotation: 90` (or `rotation: 270` if upside-down in your stand)
- Portrait: set `rotation: 0` (or `180`)
Then run `sudo systemctl restart pi-photo-frame`.

### 4. Google Photos Picker OAuth quirks
- **`Error 403: access_denied`:** You forgot to add your own Gmail address under **Google Auth Platform -> Audience -> Test users**.
- **Browser says "This site can't be reached" at `http://localhost:8085/?code=...`:** That's completely normal! Just copy the full URL from the browser's address bar and paste it into **2. Save Token** on `http://<pi-ip>:8080`.
- **Asked to reconnect after 7 days:** Personal Google Cloud apps left in **Testing** mode expire refresh tokens after 7 days. Already-downloaded photos stay cached and shuffling on your Pi forever; whenever you want to import *new* Google Photos later, just re-run the 2-click sign-in link in the web UI.

### 5. Windows deployment tips (1Password SSH & Git Bash `tar`)
- **1Password SSH Agent on Windows:** Git for Windows' `/usr/bin/scp` can't talk to 1Password's Windows SSH agent — call `C:\Windows\System32\OpenSSH\scp.exe` (and enable **1Password -> Settings -> Developer -> Use the SSH agent**).
- **GNU `tar` complaining `Cannot connect to C: resolve failed`:** Use a relative filename (`-czf pi-photo-frame.tar.gz`) instead of a `C:\...` path so GNU `tar` doesn't think `C:` is a remote SSH host.
- **Reflashed SD card `REMOTE HOST IDENTIFICATION HAS CHANGED`:** Clear the old host key with `ssh-keygen -R <pi-ip>`.
