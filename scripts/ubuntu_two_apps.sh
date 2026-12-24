#!/usr/bin/env bash
export XDG_RUNTIME_DIR=/run/user/1000
export WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-0}
export DISPLAY=${DISPLAY:-:0}
export PATH=$PATH:/snap/bin
if [ -z "$DBUS_SESSION_BUS_ADDRESS" ] && [ -S /run/user/1000/bus ]; then
  export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
fi
LOG=/tmp/coda_two_apps.log
BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
timeout 110 python3 "$BASE/linux_two_apps_check.py" > "$LOG" 2>&1
echo "rc=$?"
cat "$LOG"
