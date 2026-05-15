#!/usr/bin/env bash
# 현재 사용자의 crontab 에 로그인/로그아웃 잡을 추가한다.
# - 평일 07:50 에 시작해서 0~540초(=9분) 사이 랜덤 대기 후 로그인 -> 07:50~07:59 분포
# - 평일 16:00 에 시작해서 0~600초(=10분) 사이 랜덤 대기 후 로그아웃 -> 16:00~16:10 분포
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PYTHON:-$(command -v python3)}"
LOG_DIR="$PROJECT_DIR/logs"
mkdir -p "$LOG_DIR"

LOGIN_LINE="50 7  * * 1-5 cd $PROJECT_DIR && $PYTHON auto_attend.py login  --jitter 540 >> $LOG_DIR/login.log  2>&1"
LOGOUT_LINE="0  16 * * 1-5 cd $PROJECT_DIR && $PYTHON auto_attend.py logout --jitter 600 >> $LOG_DIR/logout.log 2>&1"

TMP="$(mktemp)"
crontab -l 2>/dev/null | grep -v "auto_attend.py" > "$TMP" || true
{
  cat "$TMP"
  echo "# erp_go2work auto attend"
  echo "$LOGIN_LINE   # auto_attend.py login"
  echo "$LOGOUT_LINE  # auto_attend.py logout"
} | crontab -
rm -f "$TMP"

echo "crontab 등록 완료:"
crontab -l | grep auto_attend.py
