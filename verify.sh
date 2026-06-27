#!/bin/bash
# verify.sh — Snore 2000 deployment check
# Run on the Pi after copying files:  bash ~/snore/verify.sh

DIR="${1:-$HOME/snore}"
echo "=== Snore 2000 Deployment Verification ==="
echo "Checking: $DIR"
echo

echo "── Versions ──"
grep "^VERSION = " "$DIR/app.py"             2>/dev/null || echo "MISSING: app.py"
grep "^VERSION = " "$DIR/snore_detector.py"  2>/dev/null || echo "MISSING: snore_detector.py"
echo

echo "── Detector: sleep window check ──"
grep -q "in_sleep_window" "$DIR/snore_detector.py" \
  && echo "✓ in_sleep_window present" \
  || echo "✗ MISSING in_sleep_window — wrong detector!"
echo

echo "── Detector: arecord check (no sounddevice) ──"
grep -q "sounddevice" "$DIR/snore_detector.py" \
  && echo "✗ sounddevice found — WRONG detector!" \
  || echo "✓ No sounddevice dependency"
grep -q "arecord" "$DIR/snore_detector.py" \
  && echo "✓ arecord present" \
  || echo "✗ MISSING arecord — wrong detector!"
echo

echo "── Static assets ──"
[ -f "$DIR/static/style.css" ]    && echo "✓ style.css"    || echo "✗ MISSING style.css"
[ -f "$DIR/static/chart.min.js" ] && echo "✓ chart.min.js" || echo "✗ MISSING chart.min.js"
echo

echo "── Templates ──"
for t in base login dashboard log trends admin; do
  f="$DIR/templates/$t.html"
  [ -f "$f" ] && echo "✓ $t.html" || echo "✗ MISSING $t.html"
done
echo

echo "── Services ──"
systemctl is-active snore-detector  2>/dev/null && echo "✓ snore-detector running"  || echo "✗ snore-detector NOT running"
systemctl is-active snore-dashboard 2>/dev/null && echo "✓ snore-dashboard running" || echo "✗ snore-dashboard NOT running"
echo

echo "── Config ──"
[ -f "$DIR/snore_config.json" ] \
  && echo "✓ snore_config.json present" \
  || echo "⚠ snore_config.json missing — will use defaults"
echo

echo "=== Done ==="
