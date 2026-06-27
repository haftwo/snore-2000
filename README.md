# 😴 Snore 2000

A Raspberry Pi-based snore detection and monitoring system. Automatically detects, records, and analyses snoring events during a configured sleep window, with a local web dashboard for review and insights.

## Features

- **Automatic detection** — listens for snoring during your configured sleep window only
- **Audio clips** — saves WAV recordings of each event
- **Live dashboard** — real-time mic level meter, pause/resume, wind-down ambient sounds
- **Event log** — paginated history with inline audio playback and volume-tier indicators
- **14-night trends** — bar chart with rolling 7-night average, best/worst night highlights
- **Admin page** — configure detection threshold, sleep window, cooldown, and credentials
- **Secure** — PBKDF2-hashed passwords, session auth

## Hardware

- Raspberry Pi (tested on Pi 4 / Pi Zero 2W)
- USB microphone (configured for `plughw:3,0` at 44100 Hz)

## Software Stack

- Python 3 + Flask
- arecord / ALSA (no PortAudio dependency — critical for headless/systemd)
- SQLite
- numpy
- Chart.js (bundled)

## Installation

### 1. Clone the repo

```bash
git clone https://github.com/YOUR_USERNAME/snore-2000.git ~/snore
cd ~/snore
```

### 2. Install dependencies

```bash
pip3 install flask numpy
# arecord is part of alsa-utils:
sudo apt install alsa-utils
```

### 3. Create default config

```bash
cat > ~/snore/snore_config.json << 'EOF'
{
  "threshold_db": -30.0,
  "sleep_window_start": "22:00",
  "sleep_window_end": "07:00",
  "paused": false,
  "cooldown_sec": 5.0,
  "username": "admin",
  "password_hash": ""
}
EOF
```

### 4. Find your microphone device

```bash
arecord -l
# Look for your USB mic, e.g. card 3 → plughw:3,0
```

Edit `snore_detector.py` and update the `DEVICE` constant if needed:

```python
DEVICE = "plughw:3,0"  # ← change to match your card number
```

### 5. Install systemd services

```bash
sudo cp snore-detector.service  /etc/systemd/system/
sudo cp snore-dashboard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now snore-detector snore-dashboard
```

### 6. Access the dashboard

Open `http://<your-pi-ip>:5000` in your browser. Default login: `admin` / `admin`

**Change your password immediately** in the Admin page.

## File Layout

```
~/snore/
├── snore_detector.py       # Audio capture & event detection
├── app.py                  # Flask dashboard
├── snore_config.json       # Runtime config (not committed)
├── snore_events.db         # SQLite event database (not committed)
├── live_level.json         # Written by detector, read by dashboard
├── clips/                  # WAV recordings (not committed)
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── dashboard.html
│   ├── log.html
│   ├── trends.html
│   └── admin.html
├── static/
│   ├── style.css
│   └── chart.min.js
├── snore-detector.service
├── snore-dashboard.service
└── verify.sh               # Post-deploy sanity check
```

## Key Technical Notes

- **No PortAudio**: The detector uses `subprocess` + `arecord` exclusively. PortAudio/sounddevice causes SIGABRT crashes in headless systemd environments.
- **Sample rate**: Hardcoded at 44100 Hz in the arecord command — do not rely on `~/.asoundrc` under systemd.
- **Non-blocking reads**: Uses `proc.stdout.read1()` not `proc.stdout.read()` to avoid blocking.
- **numpy type safety**: All numpy `float32` values are cast to Python `float` before SQLite inserts or `json.dump()`.
- **Old DB migration**: If upgrading from the original detector, `peak_db` / `duration_s` may be stored as raw 4-byte little-endian floats. The dashboard handles this automatically via `struct.unpack('<f', ...)`.

## Version

**v2.3.0**
