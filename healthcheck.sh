#!/bin/bash
# Health check untuk ai-office-tim2 (Tim 2).
# Cek API lokal tiap jalan; restart via pm2 hanya setelah 3x gagal beruntun.
# Dibuat 2026-10-29 atas perintah Insan ("tolong perbaiki").
set -u
APP_DIR="$HOME/ai-office-2d-tim2"
LOG_DIR="$APP_DIR/logs"
LOG="$LOG_DIR/healthcheck.log"
STATE="$LOG_DIR/healthcheck.failcount"
URL="http://127.0.0.1:50392/api/pm-pending"
PM2="/usr/local/bin/pm2"
THRESHOLD=3

mkdir -p "$LOG_DIR"

if curl -sS --max-time 15 -o /dev/null "$URL" 2>/dev/null; then
  echo 0 > "$STATE"
  exit 0
fi

COUNT=$(cat "$STATE" 2>/dev/null || echo 0)
COUNT=${COUNT//[^0-9]/}
[ -z "$COUNT" ] && COUNT=0
COUNT=$((COUNT + 1))
echo "$COUNT" > "$STATE"
echo "$(date "+%F %T") FAIL $COUNT: $URL tidak merespons" >> "$LOG"

if [ "$COUNT" -ge "$THRESHOLD" ]; then
  echo "$(date "+%F %T") RESTART ai-office-tim2 setelah $COUNT gagal beruntun" >> "$LOG"
  "$PM2" restart ai-office-tim2 >> "$LOG" 2>&1
  echo 0 > "$STATE"
fi
exit 0
