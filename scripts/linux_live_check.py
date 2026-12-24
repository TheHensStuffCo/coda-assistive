"""Live AT-SPI check of one Linux app with Coda Assistive's LinuxAdapter.

Run inside the Ubuntu session:  python3 linux_live_check.py <app-key>
Uses throwaway text only; never touches user documents.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from coda_assistive.platform.linux import LinuxAdapter  # noqa: E402
from coda_assistive.platform.base import FieldUnreadable, WriteRefused  # noqa: E402

THROWAWAY = "Coda throwaway test line 12345."
WRITTEN = "Coda wrote this throwaway line 67890."

APPS = {
    "gnome-text-editor": {
        "cmd": ["gnome-text-editor", "/tmp/coda_throwaway.txt"],
        "kill": ["gnome-text-editor"],
        "wait": 15,
    },
    "libreoffice": {
        "cmd": ["soffice", "--norestore", "--nologo", "--nodefault", "--writer",
                "-env:UserInstallation=file:///tmp/coda_lo_profile",
                "/tmp/coda_throwaway.odt"],
        "kill": ["soffice.bin", "oosplash"],
        "wait": 35,
        "env": {"SAL_USE_VCLPLUGIN": "gtk3"},
    },
    "firefox": {
        "cmd": ["firefox", "--new-instance",
                "file://" + os.path.expanduser("~/coda_throwaway.html")],
        "kill": ["firefox"],
        "wait": 35,
        "env": {"MOZ_ACCESSIBILITY": "1"},
    },
    "thunderbird": {
        "cmd": ["thunderbird", "--no-remote"],
        "kill": ["thunderbird"],
        "wait": 35,
    },
}


def state_names(adapter, n):
    out = []
    for s in ("ACTIVE", "FOCUSED", "EDITABLE", "SHOWING", "VISIBLE", "SENSITIVE"):
        try:
            if adapter._state(n, s):
                out.append(s)
        except Exception:
            pass
    return out


def main(key):
    cfg = APPS[key]
    env = dict(os.environ)
    env.update(cfg.get("env", {}))
    env["GNOME_ACCESSIBILITY"] = "1"
    env.setdefault("XDG_CURRENT_DESKTOP", "GNOME")
    p = subprocess.Popen(cfg["cmd"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    print(f"[{key}] started pid={p.pid}")
    adapter = LinuxAdapter()
    seen_apps = []
    deadline = time.time() + cfg["wait"]
    ok_app = None
    while time.time() < deadline:
        time.sleep(1.0)
        root = adapter._desktop()
        if root is None:
            continue
        for app in adapter._children(root):
            nm = adapter._name(app)
            if nm and nm not in seen_apps:
                seen_apps.append(nm)
            if key.split("-")[0] in nm.lower() or (key == "gnome-text-editor" and "text editor" in nm.lower()):
                ok_app = app
        if ok_app is not None:
            break
    # let the app finish starting until one of its windows reports ACTIVE (or time runs out)
    while time.time() < deadline:
        if adapter._active_window() is not None:
            break
        time.sleep(1.0)
    time.sleep(2.0)
    root = adapter._desktop()
    print("apps on bus:", [adapter._name(a) for a in adapter._children(root)])
    wins = adapter._windows(root)
    for w in wins:
        print("window:", adapter._name(w), "| role:", adapter._role(w), "| states:", state_names(adapter, w))
    act = adapter._active_window()
    print("active window:", adapter._name(act) if act is not None else None)

    # focused field
    f = adapter._focused()
    if f is None:
        print("focused: None (no focused node inside the active window)")
    else:
        print("focused:", adapter._role(f), repr(adapter._name(f)))
    print("field_key:", repr(adapter.field_key()))
    try:
        before = adapter.read_field()
        print("read_field:", repr(before))
    except FieldUnreadable as e:
        print("read_field: FieldUnreadable:", e)
        before = None
    try:
        if before is None:
            raise FieldUnreadable("skip write: nothing readable")
        adapter.write_field(WRITTEN)
        back = adapter.read_field()
        print("write_field: ok; readback:", repr(back), "| confirmed:", back == WRITTEN)
    except WriteRefused as e:
        print("write_field: WriteRefused:", e)
    except FieldUnreadable as e:
        print("write_field: skipped:", e)

    # list controls and try clicking a harmless one (never a destructive button)
    try:
        ctrls = adapter.list_controls()
    except Exception as e:
        ctrls = []
        print("list_controls error:", e)
    print("controls:", [(c.name, c.kind) for c in ctrls[:14]])
    safe = next((c for c in ctrls if c.name.lower() in ("cancel", "close", "ok", "save", "file", "edit", "view")), None)
    if safe is not None:
        try:
            res = adapter.invoke_control(safe)
            print(f"click {safe.name!r}:", res)
        except Exception as e:
            print(f"click {safe.name!r}: ActionFailed:", e)
    # restore nothing: throwaway content only
    for pat in cfg["kill"]:
        subprocess.run(["pkill", "-x", pat], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        p.terminate()
    except Exception:
        pass
    print(f"[{key}] done")


if __name__ == "__main__":
    main(sys.argv[1])
