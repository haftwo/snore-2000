#!/usr/bin/env python3
"""
Snore 2000 - Dashboard v2.3.0
Flask web app for reviewing snore events.
"""

from flask import (Flask, render_template, request, jsonify,
                   send_from_directory, redirect, url_for,
                   session, Response)
import sqlite3, json, os, csv, io, hashlib, hmac, struct
from datetime import datetime, date, timedelta
from functools import wraps

VERSION = "2.3.0"

BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
DB_PATH    = os.path.join(BASE_DIR, "snore_events.db")
CONFIG_PATH= os.path.join(BASE_DIR, "snore_config.json")
CLIPS_DIR  = os.path.join(BASE_DIR, "clips")
LIVE_PATH  = os.path.join(BASE_DIR, "live_level.json")

app = Flask(__name__)
app.secret_key = os.urandom(24)

NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}

# ── Config ────────────────────────────────────────────────────────────────────

_cfg_cache = {}
_cfg_mtime = 0

def load_config():
    global _cfg_cache, _cfg_mtime
    try:
        m = os.path.getmtime(CONFIG_PATH)
        if m != _cfg_mtime:
            with open(CONFIG_PATH) as f:
                _cfg_cache = json.load(f)
            _cfg_mtime = m
    except Exception:
        pass
    return _cfg_cache

def save_config(data):
    with open(CONFIG_PATH, "w") as f:
        json.dump(data, f, indent=2)
    global _cfg_mtime
    _cfg_mtime = 0  # invalidate cache

DEFAULT_CFG = {
    "threshold_db": -30.0,
    "sleep_window_start": "22:00",
    "sleep_window_end": "07:00",
    "paused": False,
    "cooldown_sec": 5.0,
    "username": "admin",
    "password_hash": ""
}

def get_cfg():
    cfg = load_config()
    out = dict(DEFAULT_CFG)
    out.update(cfg)
    return out

# ── Auth ──────────────────────────────────────────────────────────────────────

def hash_password(pw):
    import hashlib, os
    salt = os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 260000).hex()
    return f"{salt}:{h}"

def verify_password(pw, stored):
    if not stored or ":" not in stored:
        return pw == "admin"  # default
    salt, h = stored.split(":", 1)
    candidate = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 260000).hex()
    return hmac.compare_digest(candidate, h)

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        cfg = get_cfg()
        u = request.form.get("username", "")
        p = request.form.get("password", "")
        if u == cfg["username"] and verify_password(p, cfg.get("password_hash", "")):
            session["logged_in"] = True
            return redirect(url_for("dashboard"))
        error = "Invalid credentials"
    resp = Response(render_template("login.html", error=error, version=VERSION), headers=NO_CACHE)
    return resp

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ── DB helpers ────────────────────────────────────────────────────────────────

def safe_float(val):
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, (bytes, bytearray)) and len(val) == 4:
        return float(struct.unpack('<f', val)[0])
    try:
        return float(val)
    except Exception:
        return 0.0

def get_events(page=1, per_page=20):
    offset = (page - 1) * per_page
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM snore_events ORDER BY timestamp DESC LIMIT ? OFFSET ?",
        (per_page, offset)
    ).fetchall()
    total = conn.execute("SELECT COUNT(*) FROM snore_events").fetchone()[0]
    conn.close()
    events = []
    for r in rows:
        events.append({
            "id": r["id"],
            "timestamp": r["timestamp"],
            "duration_s": safe_float(r["duration_s"]),
            "peak_db": safe_float(r["peak_db"]),
            "clip_path": r["clip_path"],
        })
    return events, total

def get_nightly_stats(days=14):
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("""
        SELECT
            substr(timestamp, 1, 10) as night,
            COUNT(*) as count,
            AVG(duration_s) as avg_dur,
            MAX(peak_db) as max_db
        FROM snore_events
        WHERE timestamp >= date('now', ?)
        GROUP BY night
        ORDER BY night
    """, (f"-{days} days",)).fetchall()
    conn.close()
    result = []
    for r in rows:
        result.append({
            "night": r[0],
            "count": r[1],
            "avg_dur": safe_float(r[2]),
            "max_db": safe_float(r[3]),
        })
    return result

# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
@login_required
def dashboard():
    cfg = get_cfg()
    resp = Response(render_template("dashboard.html", cfg=cfg, version=VERSION), headers=NO_CACHE)
    return resp

@app.route("/log")
@login_required
def log():
    page = int(request.args.get("page", 1))
    events, total = get_events(page=page, per_page=20)
    pages = (total + 19) // 20
    resp = Response(render_template("log.html", events=events, page=page,
                                    pages=pages, total=total, version=VERSION), headers=NO_CACHE)
    return resp

@app.route("/trends")
@login_required
def trends():
    stats = get_nightly_stats(14)
    resp = Response(render_template("trends.html", stats=stats, version=VERSION), headers=NO_CACHE)
    return resp

@app.route("/admin", methods=["GET", "POST"])
@login_required
def admin():
    cfg = get_cfg()
    message = None
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_settings":
            cfg["threshold_db"] = float(request.form.get("threshold_db", -30))
            cfg["sleep_window_start"] = request.form.get("sleep_window_start", "22:00")
            cfg["sleep_window_end"] = request.form.get("sleep_window_end", "07:00")
            cfg["cooldown_sec"] = float(request.form.get("cooldown_sec", 5))
            save_config(cfg)
            message = "Settings saved."
        elif action == "update_credentials":
            new_user = request.form.get("username", "").strip()
            new_pw   = request.form.get("password", "")
            if new_user:
                cfg["username"] = new_user
            if new_pw:
                cfg["password_hash"] = hash_password(new_pw)
            save_config(cfg)
            message = "Credentials updated."
    resp = Response(render_template("admin.html", cfg=cfg, message=message, version=VERSION), headers=NO_CACHE)
    return resp

# ── API endpoints ─────────────────────────────────────────────────────────────

@app.route("/api/live_level")
@login_required
def api_live_level():
    try:
        with open(LIVE_PATH) as f:
            return jsonify(json.load(f))
    except Exception:
        return jsonify({"db": -96.0, "ts": 0})

@app.route("/api/toggle_pause", methods=["POST"])
@login_required
def api_toggle_pause():
    cfg = get_cfg()
    cfg["paused"] = not cfg.get("paused", False)
    save_config(cfg)
    return jsonify({"paused": cfg["paused"]})

@app.route("/api/delete_event/<int:event_id>", methods=["POST"])
@login_required
def api_delete_event(event_id):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT clip_path FROM snore_events WHERE id=?", (event_id,)).fetchone()
    if row and row[0]:
        clip = os.path.join(CLIPS_DIR, row[0])
        if os.path.exists(clip):
            os.remove(clip)
    conn.execute("DELETE FROM snore_events WHERE id=?", (event_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/export_csv")
@login_required
def api_export_csv():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT id, timestamp, duration_s, peak_db, clip_path FROM snore_events ORDER BY timestamp DESC").fetchall()
    conn.close()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["id", "timestamp", "duration_s", "peak_db", "clip_path"])
    for r in rows:
        w.writerow([r[0], r[1], safe_float(r[2]), safe_float(r[3]), r[4]])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=snore_events.csv"})

@app.route("/clips/<path:filename>")
@login_required
def serve_clip(filename):
    return send_from_directory(CLIPS_DIR, filename)

# ── Entrypoint ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
