#!/bin/bash
# Start the trainer automatically at login and keep it running, so the
# morning brief and evening summary go out on schedule.
# Usage: scripts/install_launchd.sh [--lan]   (--lan lets your phone open it on home Wi-Fi)
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
HOST=127.0.0.1
if [[ "${1:-}" == "--lan" ]]; then
  HOST=0.0.0.0
  grep -q '^DASHBOARD_PASSWORD=.\+' "$DIR/.env" 2>/dev/null || { echo "Set DASHBOARD_PASSWORD in .env before exposing on your network."; exit 1; }
fi
PLIST="$HOME/Library/LaunchAgents/com.training-optimizer.plist"
LOG="$HOME/Library/Logs/training-optimizer.log"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.training-optimizer</string>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>ProgramArguments</key><array>
    <string>$DIR/.venv/bin/python</string><string>-m</string><string>trainer.cli</string>
    <string>serve</string><string>--host</string><string>$HOST</string><string>--port</string><string>8000</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>5</integer>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
PL
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Installed. Dashboard: http://localhost:8000  (logs: $LOG)"
echo "Remove with: launchctl unload $PLIST && rm $PLIST"
