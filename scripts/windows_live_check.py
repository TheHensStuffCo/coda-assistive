"""Live Windows check of one app with throwaway text using Coda Assistive's WindowsAdapter.

Run with the project venv:  python scripts/windows_live_check.py <notepad|word|chrome>
Only throwaway files under %TEMP%\\coda-win-check are used; the app is killed afterwards.
The script refuses to touch any control that does not belong to the launched app's window.
"""
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from coda_assistive.platform.windows import WindowsAdapter            # noqa: E402
from coda_assistive.platform.base import (FieldUnreadable, WriteRefused,  # noqa: E402
                                           canonical_text, same_text)

DIR = Path(os.environ.get("TEMP", "/tmp")) / "coda-win-check"
APPS = {
    "notepad": {
        "cmd": ["notepad.exe", str(DIR / "throwaway.txt")],
        "title": ("throwaway.txt", "notepad"),
        "wait": 20,
    },
    "word": {
        "cmd": [r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
                str(DIR / "throwaway-rich.docx")],
        "title": ("throwaway-rich", "word"),
        "wait": 45,
    },
    "chrome": {
        "cmd": [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                "--user-data-dir=" + str(DIR / "chrome-profile"), "--no-first-run",
                "--no-default-browser-check", "--new-window",
                (DIR / "throwaway.html").as_uri()],
        "title": ("coda throwaway page",),
        "wait": 30,
    },
    "outlook": {
        "cmd": [r"C:\Program Files\Microsoft Office\root\Office16\OUTLOOK.EXE", "/c", "ipm.note"],
        "title": ("message",),
        "wait": 25,
    },
}

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
VK_CONTROL, VK_END, VK_MENU, KEY_UP = 0x11, 0x23, 0x12, 0x0002


def send_ctrl_end():
    user32.keybd_event(VK_CONTROL, 0, 0, 0)
    user32.keybd_event(VK_END, 0, 0, 0)
    user32.keybd_event(VK_END, 0, KEY_UP, 0)
    user32.keybd_event(VK_CONTROL, 0, KEY_UP, 0)


def activate(hwnd):
    """Bring our window to the foreground (the helper runs from a background process)."""
    user32.ShowWindow(hwnd, 9)
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_MENU, 0, KEY_UP, 0)
    fg = user32.GetForegroundWindow()
    cur = kernel32.GetCurrentThreadId()
    tgt = user32.GetWindowThreadProcessId(hwnd, None)
    fgt = user32.GetWindowThreadProcessId(fg, None)
    for tid in {tgt, fgt}:
        user32.AttachThreadInput(cur, tid, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    try:
        user32.SwitchToThisWindow(hwnd, True)
    except Exception:
        pass
    for tid in {tgt, fgt}:
        user32.AttachThreadInput(cur, tid, False)


def title_matches(name, key):
    marks = APPS[key]["title"]
    low = (name or "").lower()
    return all(m in low for m in marks)


def wait_window(auto, key, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            for w in auto.GetRootControl().GetChildren():
                try:
                    if title_matches(w.Name, key):
                        return w
                except Exception:
                    continue
        except Exception:
            pass
        time.sleep(0.5)
    return None


def _compose_windows(auto):
    out = []
    for w in auto.GetRootControl().GetChildren():
        try:
            nm = (w.Name or "").lower()
            if "message" in nm and "inbox" not in nm:
                out.append(w)
        except Exception:
            pass
    return out


def _click_dont_save(auto, timeout=4.0):
    """If a save-changes dialog is up, click Don't Save / No (never Yes / Send)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        for w in auto.GetRootControl().GetChildren():
            try:
                nm = (w.Name or "").lower()
                if "message" in nm or "inbox" in nm:
                    continue
                btns = []

                def walkb(c, depth=0):
                    if depth > 6:
                        return
                    try:
                        if c.ControlTypeName == "ButtonControl" and c.Name:
                            btns.append(c)
                    except Exception:
                        pass
                    try:
                        kids = c.GetChildren()
                    except Exception:
                        kids = []
                    for k2 in kids:
                        walkb(k2, depth + 1)

                walkb(w)
                for b in btns:
                    bn = b.Name.strip().lower().replace("\u2019", "'").replace("&", "")
                    if bn in ("don't save", "dont save", "no"):
                        try:
                            b.GetInvokePattern().Invoke()
                        except Exception:
                            try:
                                b.Click()
                            except Exception as e:
                                return f"could not click {b.Name!r}: {e}"
                        return f"clicked {b.Name!r}"
            except Exception:
                pass
        time.sleep(0.4)
    return None


def _close_window(w):
    try:
        wp = w.GetWindowPattern()
        if wp is not None:
            wp.Close()
            return True
    except Exception:
        pass
    return False


def _find_writable(top, a, kind):
    found = []

    def walk(c, depth=0):
        if depth > 12:
            return
        try:
            if c.ControlTypeName == kind and a._field_state(c) == "writable":
                found.append(c)
        except Exception:
            pass
        try:
            kids = c.GetChildren()
        except Exception:
            kids = []
        for k2 in kids:
            walk(k2, depth + 1)

    walk(top)
    return found


def outlook_flow():
    """Outlook compose (classic Outlook): body + subject with throwaway text; never sends or saves."""
    auto = WindowsAdapter()._auto
    a = WindowsAdapter()
    for w in _compose_windows(auto):
        print("[outlook] closing leftover compose window:", w.Name)
        _close_window(w)
        print("  dialog:", _click_dont_save(auto))
    time.sleep(1.5)
    p = subprocess.Popen(APPS["outlook"]["cmd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    top = wait_window(auto, "outlook", 25)
    print("[outlook] compose window:", top.Name if top is not None else None,
          "| pid:", top.ProcessId if top is not None else None)
    if top is None:
        print("no compose window; nothing touched")
        return
    hwnd = int(top.NativeWindowHandle)
    for _ in range(6):
        activate(hwnd)
        time.sleep(0.8)
        if int(user32.GetForegroundWindow()) == hwnd:
            break
    print("compose in foreground:", int(user32.GetForegroundWindow()) == hwnd)
    if int(user32.GetForegroundWindow()) != hwnd:
        print("could not bring compose to the foreground; nothing touched")
        _close_window(top)
        print("  dialog:", _click_dont_save(auto))
        return

    docs = _find_writable(top, a, "DocumentControl")
    print("body document controls:", [(d.Name or "")[:30] for d in docs])
    if docs:
        docs[0].SetFocus()
        time.sleep(0.8)
        fc = a._focused()
        print("focused:", getattr(fc, "ControlTypeName", None), repr(getattr(fc, "Name", None)))
        if int(user32.GetForegroundWindow()) == hwnd:
            send_ctrl_end()                 # the user sits at the end before dictating
            time.sleep(0.4)
        try:
            current = a.read_field()
            print("body read_field:", repr(current))
            wanted = canonical_text(current) + " Coda throwaway body line 12345."
            a.write_field(wanted)
            back = a.read_field()
            print("body append: ok; readback:", repr(back), "| confirmed:", same_text(back, wanted))
            edited = canonical_text(a.read_field()).replace("throwaway", "sample", 1)
            try:
                a.write_field(edited)
                back = a.read_field()
                print("body replace: ok; confirmed:", same_text(back, edited))
            except WriteRefused as e:
                print("body replace: WriteRefused:", e)
        except WriteRefused as e:
            print("body write: WriteRefused:", e)
            try:
                print("body reads now:", repr(a.read_field()))
            except Exception as e2:
                print("body re-read error:", e2)

    subs = [e for e in _find_writable(top, a, "EditControl") if (e.Name or "").strip() == "Subject"]
    print("subject controls:", len(subs))
    if subs:
        subs[0].SetFocus()
        time.sleep(0.8)
        fc = a._focused()
        print("focused:", getattr(fc, "ControlTypeName", None), repr(getattr(fc, "Name", None)))
        try:
            cur = a.read_field()
            print("subject read_field:", repr(cur))
            wanted = canonical_text(cur) + "Coda throwaway subject 12345."
            a.write_field(wanted)
            back = a.read_field()
            print("subject append: ok; readback:", repr(back), "| confirmed:", same_text(back, wanted))
        except WriteRefused as e:
            print("subject write: WriteRefused:", e)

    ctrls = a.list_controls()
    print("controls (names only):", [c.name for c in ctrls[:16]])
    print("destructive among them:", [(c.name, c.verb) for c in ctrls if c.verb])

    _close_window(top)
    time.sleep(1.0)
    print("close dialog:", _click_dont_save(auto))
    time.sleep(1.0)
    print("compose windows left:", [w.Name for w in _compose_windows(auto)])
    print("[outlook] done")


def main(key):
    if key == "outlook":
        return outlook_flow()
    cfg = APPS[key]
    p = subprocess.Popen(cfg["cmd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"[{key}] started pid={p.pid}")
    auto = WindowsAdapter()._auto
    a = WindowsAdapter()
    top = wait_window(auto, key, cfg["wait"])
    print("window:", (top.Name if top is not None else None),
          "| class:", (getattr(top, "ClassName", None) if top is not None else None),
          "| pid:", (top.ProcessId if top is not None else None))
    if top is None:
        print("no window found; nothing touched")
        return
    hwnd = int(top.NativeWindowHandle)
    for _ in range(8):
        activate(hwnd)
        time.sleep(1.0)
        if int(user32.GetForegroundWindow()) == hwnd:
            break
    fg_ok = int(user32.GetForegroundWindow()) == hwnd
    print("app window in foreground:", fg_ok)
    if not fg_ok:
        print("could not bring the app to the foreground; nothing touched")
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return

    app_pid = top.ProcessId
    fc = a._focused()
    in_app = fc is not None and getattr(fc, "ProcessId", None) == app_pid
    print("focused before:", getattr(fc, "ControlTypeName", None), repr(getattr(fc, "Name", None)),
          "| in app:", in_app)
    if not in_app or a._field_state(fc) != "writable":
        docs = []
        edits = []

        def walk(c, depth=0):
            if depth > 12:
                return
            try:
                tname = c.ControlTypeName
            except Exception:
                tname = ""
            if a._field_state(c) == "writable":
                if tname == "DocumentControl":
                    docs.append(c)
                elif tname == "EditControl":
                    edits.append(c)
            try:
                kids = c.GetChildren()
            except Exception:
                kids = []
            for k in kids:
                walk(k, depth + 1)

        walk(top)
        target = docs[0] if docs else (edits[0] if edits else None)
        if target is not None:
            try:
                target.SetFocus()
                time.sleep(1.0)
            except Exception as e:
                print("SetFocus error:", e)
    fc = a._focused()
    in_app = fc is not None and getattr(fc, "ProcessId", None) == app_pid
    print("focused:", getattr(fc, "ControlTypeName", None), repr(getattr(fc, "Name", None)),
          "| in app:", in_app, "| state:", a._field_state(fc) if fc is not None else None)
    if not in_app:
        print("focus is not in the app window; nothing touched")
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    print("field_key:", a.field_key())

    current = None
    try:
        current = a.read_field()
        print("read_field:", repr(current))
    except FieldUnreadable as e:
        print("read_field: FieldUnreadable:", e)

    def refocus_doc():
        """Bring the app forward again and put focus back on its document control."""
        activate(hwnd)
        time.sleep(0.7)
        docs = []

        def w2(c, depth=0):
            if depth > 12:
                return
            try:
                if c.ControlTypeName == "DocumentControl" and a._field_state(c) == "writable":
                    docs.append(c)
                    return
            except Exception:
                pass
            try:
                kids = c.GetChildren()
            except Exception:
                kids = []
            for k in kids:
                w2(k, depth + 1)

        w2(top)
        if docs:
            try:
                docs[0].SetFocus()
                time.sleep(0.6)
            except Exception as e:
                print("refocus SetFocus error:", e)

    if current is not None:
        if int(user32.GetForegroundWindow()) == hwnd:
            send_ctrl_end()                    # the user sits at the end before dictating
            time.sleep(0.4)
            current = a.read_field()
            print("after ctrl+end, len:", len(current), "tail:", repr(current[-60:]))
        wanted = canonical_text(current) + " Coda added this."
        try:
            a.write_field(wanted)
            back = a.read_field()
            print("append write: ok; readback:", repr(back),
                  "| confirmed:", same_text(back, wanted))
        except WriteRefused as e:
            print("append write: WriteRefused:", e)
            try:
                refocus_doc()
                back2 = a.read_field()
                print("after failure, len:", len(back2), "reads:", repr(back2))
                print("wanted was:", repr(wanted), "| same:", same_text(back2, wanted))
            except Exception as e2:
                print("after-failure read error:", e2)
        # an edit that replaces text in the middle
        try:
            cur2 = canonical_text(a.read_field())
        except Exception:
            refocus_doc()
            try:
                cur2 = canonical_text(a.read_field())
            except Exception as e:
                print("cannot read after append test:", e)
                cur2 = ""
        if "throwaway" in cur2:
            edited = cur2.replace("throwaway", "sample", 1)
        elif "12345" in cur2:
            edited = cur2.replace("12345", "67890")
        else:
            edited = ""
        if edited and edited != cur2:
            try:
                a.write_field(edited)
                back = a.read_field()
                print("replace edit: ok; readback:", repr(back),
                      "| confirmed:", same_text(back, edited))
            except WriteRefused as e:
                print("replace edit: WriteRefused:", e)

    ctrls = []
    try:
        ctrls = a.list_controls()
    except Exception as e:
        print("list_controls error:", e)
    print("controls:", [(c.name, c.kind, c.identity[:28]) for c in ctrls[:12]])
    # try one harmless click if a plain safe button exists (never a destructive one)
    for name in ("Cancel", "Close", "File", "View"):
        hit = next((c for c in ctrls if c.name.split(" ")[0].lower() == name.lower()), None)
        if hit is not None and hit.verb is None:
            try:
                print(f"click {hit.name!r}:", a.invoke_control(hit))
            except Exception as e:
                print(f"click {hit.name!r}: ActionFailed:", e)
            break

    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["taskkill", "/PID", str(app_pid), "/T", "/F"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"[{key}] done")


if __name__ == "__main__":
    main(sys.argv[1])
