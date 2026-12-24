#!/usr/bin/env bash
# usage: ubuntu_capture.sh <app-key|setup>
BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG=/tmp/coda_check_$1.log
timeout 90 bash "$BASE/ubuntu_run_check.sh" "$1" > "$LOG" 2>&1
rc=$?
echo "rc=$rc"
cat "$LOG"
