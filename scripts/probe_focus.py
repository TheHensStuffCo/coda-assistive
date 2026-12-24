# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Manual Linux check: focus, read, write, controls, click on a zenity entry.

Open a terminal in the desktop session you want to test and run:

    python3 scripts/probe_focus.py
    python3 scripts/probe_focus.py --wayland wayland-1 --desktop GNOME

The second form launches zenity on a nested GNOME shell (GNOME 49+ devkit).
Exit code 0 means every step matched.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coda_assistive.platform.linux import LinuxAdapter  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wayland", help="WAYLAND_DISPLAY for the zenity window")
    ap.add_argument("--desktop", default="GNOME", help="XDG_CURRENT_DESKTOP for zenity")
    ap.add_argument("--text", default="hello from coda probe")
    ap.add_argument("--keep", action="store_true", help="leave the window open")
    args = ap.parse_args()

    if not shutil.which("zenity"):
        print("zenity not installed (sudo apt install zenity)")
        return 2
    env = dict(os.environ, XDG_CURRENT_DESKTOP=args.desktop, XDG_SESSION_TYPE="wayland")
    if args.wayland:
        env["WAYLAND_DISPLAY"] = args.wayland
    proc = subprocess.Popen(
        ["zenity", "--entry", "--title=Coda Assistive probe", "--text=Type here"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    ok = False
    try:
        time.sleep(3.0)
        adapter = LinuxAdapter()
        node = adapter._focused()
        info = (adapter._role(node), adapter._name(node)) if node is not None else None
        print("focused:", info)
        if info is None or info[0] not in ("text", "entry"):
            print("no focused text field found")
            return 1
        before = adapter.read_field_text()
        print("read before:", repr(before))
        adapter.write_field(args.text)
        after = adapter.read_field_text()
        print("read after :", repr(after))
        controls = adapter.list_controls()
        print("controls:", [c.name for c in controls])
        ok = after == args.text and bool(controls)
        btn = next((c for c in controls if c.name == "OK"), None)
        if btn is not None and not args.keep:
            print("click:", adapter.invoke_control(btn))
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                print("window did not close")
                ok = False
        print("result:", "ok" if ok else "mismatch")
    finally:
        if proc.poll() is None:
            proc.terminate()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
