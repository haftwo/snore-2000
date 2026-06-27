#!/usr/bin/env python3
"""
Snore 2000 - Detector v2.3.0
Uses arecord (ALSA) — no PortAudio/sounddevice dependency.
Records only within the configured sleep window.
"""

import subprocess
import numpy as np
import sqlite3
import json
import os
import time
import wave
import struct
from datetime import datetime, time as dtime

VERSION = "2.3.0"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "snore_events.db")
CONFIG_PATH = os.path.join(BASE_DIR, "snore_config.json")
CLIPS_DIR = os.path.join(BASE_DIR, "clips")
LIVE_LEVEL_PATH = os.path.join(BASE_DIR, "live_level.json")

SAMPLE_RATE = 44100
CHANNELS = 1
CHUNK_SECONDS = 0.5
CHUNK_FRAMES = int(SAMPLE_RATE * CHUNK_SECONDS)
DEVICE = "plughw:3,0"

os.makedirs(CLIPS_DIR, exist_ok=True)

# ── Config ────────────────────────────────────────────────────────────────────

_config_cache = {}
_config_mtime = 0

def load_config():
    global _config_cache, _config_mtime
    try:
        mtime = os.path.getmtime(CONFIG_PATH)
        if mtime != _config_mtime:
            with open(CONFIG_PATH) as f:
                _config_cache = json.load(f)
            _config_mtime = mtime
    except Exception:
        pass
    return _config_cache

def get_cfg(key, default):
    return load_config().get(key, default)

# ── Sleep window ──────────────────────────────────────────────────────────────

def in_sleep_window():
    start_str = get_cfg("sleep_window_start", "22:00")
    end_str   = get_cfg("sleep_window_end",   "07:00")
    try:
        sh, sm = map(int, start_str.split(":"))
        eh, em = map(int, end_str.split(":"))
        start = dtime(sh, sm)
        end   = dtime(eh, em)
        now   = datetime.now().time()
        if start > end:  # overnight window
            return now >= start or now < end
        else:
            return start <= now < end
    except Exception:
        return True  # fail open

# ── Database ──────────────────────────────────────────────────────────────────

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS snore_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            duration_s REAL,
            peak_db    REAL,
            clip_path  TEXT
        )
    """)
    conn.commit()
    conn.close()

def save_event(timestamp, duration_s, peak_db, clip_path):
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO snore_events (timestamp, duration_s, peak_db, clip_path) VALUES (?,?,?,?)",
        (timestamp, float(duration_s), float(peak_db), clip_path)
    )
    conn.commit()
    conn.close()

# ── Live level ────────────────────────────────────────────────────────────────

def write_live_level(db_val):
    try:
        with open(LIVE_LEVEL_PATH, "w") as f:
            json.dump({"db": float(db_val), "ts": time.time()}, f)
    except Exception:
        pass

# ── Audio helpers ─────────────────────────────────────────────────────────────

def pcm_to_db(pcm_bytes):
    if not pcm_bytes:
        return -96.0
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    rms = np.sqrt(np.mean(samples ** 2))
    if rms < 1:
        return -96.0
    return float(20 * np.log10(rms / 32768.0))

def save_wav(clip_path, frames_bytes):
    with wave.open(clip_path, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(frames_bytes)

# ── Main loop ─────────────────────────────────────────────────────────────────

def run():
    init_db()
    print(f"Snore 2000 Detector v{VERSION} starting")

    cmd = [
        "arecord",
        "-D", DEVICE,
        "-f", "S16_LE",
        "-r", str(SAMPLE_RATE),
        "-c", str(CHANNELS),
        "--buffer-size=4096",
        "-t", "raw",
        "-"
    ]

    chunk_size = CHUNK_FRAMES * 2  # 16-bit = 2 bytes per sample

    while True:
        print("Starting arecord process...")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

        recording = False
        rec_frames = b""
        rec_start = None
        peak_db = -96.0
        last_event_time = 0

        try:
            while True:
                chunk = proc.stdout.read1(chunk_size)
                if not chunk:
                    time.sleep(0.05)
                    continue

                db = pcm_to_db(chunk)
                write_live_level(db)

                cfg = load_config()
                threshold = float(cfg.get("threshold_db", -30.0))
                cooldown  = float(cfg.get("cooldown_sec", 5.0))
                paused    = bool(cfg.get("paused", False))

                if paused or not in_sleep_window():
                    if recording:
                        recording = False
                        rec_frames = b""
                    continue

                if db >= threshold:
                    if not recording:
                        recording = True
                        rec_start = datetime.now()
                        rec_frames = b""
                        peak_db = db
                        print(f"Event start @ {rec_start.isoformat()} ({db:.1f} dB)")
                    else:
                        peak_db = max(peak_db, db)
                    rec_frames += chunk

                else:
                    if recording:
                        duration = (datetime.now() - rec_start).total_seconds()
                        if duration >= 0.5:
                            now_ts = time.time()
                            if now_ts - last_event_time >= cooldown:
                                ts_str = rec_start.strftime("%Y%m%d_%H%M%S")
                                clip_name = f"snore_{ts_str}.wav"
                                clip_path = os.path.join(CLIPS_DIR, clip_name)
                                save_wav(clip_path, rec_frames)
                                save_event(
                                    rec_start.isoformat(),
                                    float(duration),
                                    float(peak_db),
                                    clip_name
                                )
                                print(f"Saved: {clip_name} ({duration:.1f}s, {peak_db:.1f} dB)")
                                last_event_time = now_ts
                        recording = False
                        rec_frames = b""
                        peak_db = -96.0

        except Exception as e:
            print(f"Detector error: {e}")
        finally:
            proc.terminate()
            proc.wait()

        print("arecord died — restarting in 2s")
        time.sleep(2)

if __name__ == "__main__":
    run()
