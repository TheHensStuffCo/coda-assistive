#!/usr/bin/env bash
# usage: ubuntu_run_check.sh <setup|app-key>
export XDG_RUNTIME_DIR=/run/user/1000
export WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-0}
export DISPLAY=${DISPLAY:-:0}
export PATH=$PATH:/snap/bin
if [ -z "$DBUS_SESSION_BUS_ADDRESS" ] && [ -S /run/user/1000/bus ]; then
  export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
fi
BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "$1" = "setup" ]; then
  bash "$BASE/ubuntu_live_setup.sh"
else
  python3 "$BASE/linux_live_check.py" "$1"
fi
