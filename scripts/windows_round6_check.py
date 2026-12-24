"""Round-6 live check: insert, change, scratch and undo in real apps with throwaway text.

ONLY run this when the person using the PC is away from it (it takes the foreground and
sends keys).  Run with the project venv:
    python scripts/windows_round6_check.py <word|web|textbox|notepad>

  word    : Microsoft Word on the throwaway rich .docx (bold heading, table, picture)
  web     : Chrome, contenteditable web editor (throwaway-web.html)
  textbox : Chrome, plain textarea (throwaway-textbox.html)
  notepad : Windows 11 Notepad on throwaway-lines.txt

Each run checks: dictation insert, "scratch that", insert again, "change second to
third", "undo that" (the change) and "undo that" (Coda's own last insertion), comparing
words, line breaks and formatting before and after.  Throwaway files only.
"""
import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

from windows_round5_check import (CHROME_EXE, DIR, WORD_EXE, activate, bring_foreground,  # noqa: E402
                                  caret_info, chrome_pids_for, desc, docx_format,
                                  find_writable, focus_field, guard, kill_chrome_profile,
                                  ours, rest_unchanged, safe_key, say, start_app,
                                  window_title, word_running)

from coda_assistive.platform.base import FieldUnreadable          # noqa: E402
from coda_assistive.platform.windows import (WindowsAdapter, clipboard_get,  # noqa: E402
                                               clipboard_set)

HERE_SCRIPT = HERE
CLIP = "CLIPBOARD TEST"


def clip_ok(tag: str) -> bool:
    try:
        c = clipboard_get()
    except Exception as e:
        print(f"  [{tag}] clipboard read error: {e}")
        return False
    ok = (c == CLIP)
    print(f"  [{tag}] clipboard still CLIPBOARD TEST: {ok}")
    return ok


def line_stats(t: str) -> dict:
    return {"crlf": t.count("\r\n"), "cr": t.count("\r"), "lf": t.count("\n"), "len": len(t)}


def breaks(t: str) -> dict:
    return {"crlf": t.count("\r\n"), "cr": t.count("\r"), "lf": t.count("\n")}


def changed(before: str, after: str, exp_old=None, exp_new=None):
    start, end, old, new = WindowsAdapter._range_diff(before, after)
    rest = (after[:start] == before[:start]
            and after[start + len(new):] == before[end:])
    print(f"    change: old={old!r} -> new={new!r} at {start}..{end} | rest unchanged: {rest}")
    if exp_old is not None:
        print(f"    expected: old={exp_old!r} match={old == exp_old} | new={exp_new!r} match={new == exp_new}")
    return old, new, rest


def fmt_none(tag: str) -> str:
    return f"({tag}: plain text, no formatting to compare)"


def settle(a, hwnd, fld, tries: int = 5) -> bool:
    """Wait for startup windows of the same app to close; re-activate our window if needed."""
    for _ in range(tries):
        if ours(a, hwnd, fld):
            return True
        try:
            activate(hwnd)
        except Exception:
            pass
        time.sleep(0.7)
    return ours(a, hwnd, fld)


def run_sequence(a, hwnd, fld, label: str, fmt_fn, fld_desc: str = ""):
    print(f"[{label}] field: {fld_desc}")
    if not guard(a, hwnd, fld, "baseline read"):
        return False
    before = a.read_field()
    print("  baseline:", repr(before))
    print("  baseline has no CLIPBOARD TEST:", CLIP not in before)
    print("  baseline lines:", line_stats(before))
    fmt0 = fmt_fn("baseline")
    print("  baseline fmt:", fmt0)
    app = start_app(a, hwnd, fld)
    if app is None:
        return False

    # 1. insert (dictation)
    r = say(app, a, hwnd, fld, "first")
    if r is None:
        return False
    a1 = a.read_field()
    print("  after insert:", repr(a1))
    print("  after insert has no CLIPBOARD TEST:", CLIP not in a1, "| clip ok:", clip_ok("after insert"))
    print("  after insert lines:", line_stats(a1))
    changed(before, a1)
    fmt1 = fmt_fn("after insert")
    print("  after insert fmt:", fmt1)

    # 2. scratch that (removes only the inserted words, by Delete on the selected range)
    r = say(app, a, hwnd, fld, "scratch that")
    if r is None:
        return False
    a2 = a.read_field()
    print("  after scratch:", repr(a2))
    print("  after scratch has no CLIPBOARD TEST:", CLIP not in a2)
    print("  after scratch equals baseline:", a2 == before,
          "| line breaks equal:", breaks(a2) == breaks(before))
    fmt2 = fmt_fn("after scratch")
    print("  after scratch fmt:", fmt2)

    # 3. insert again
    r = say(app, a, hwnd, fld, "second")
    if r is None:
        return False
    a3 = a.read_field()
    print("  after insert 2:", repr(a3))
    print("  after insert 2 has no CLIPBOARD TEST:", CLIP not in a3, "| clip ok:", clip_ok("after insert 2"))
    changed(before, a3)

    # 4. change second -> third (verified range select + paste)
    r = say(app, a, hwnd, fld, "change second to third")
    if r is None:
        return False
    a4 = a.read_field()
    print("  after change:", repr(a4))
    print("  after change has no CLIPBOARD TEST:", CLIP not in a4, "| clip ok:", clip_ok("after change"))
    old, new, rest = changed(a3, a4, "Second", "Third")
    print("  after change line breaks equal before change:", breaks(a4) == breaks(a3),
          "| rest unchanged:", rest)
    fmt4 = fmt_fn("after change")
    print("  after change fmt:", fmt4)

    # 5. undo the change
    r = say(app, a, hwnd, fld, "undo that")
    if r is None:
        return False
    a5 = a.read_field()
    print("  after undo(change) equals after insert 2:", a5 == a3, "|", repr(a5))
    print("  after undo(change) has no CLIPBOARD TEST:", CLIP not in a5)

    # 6. undo Coda's own last insertion
    r = say(app, a, hwnd, fld, "undo that")
    if r is None:
        return False
    a6 = a.read_field()
    print("  after undo(insert) equals baseline:", a6 == before, "|", repr(a6))
    print("  after undo(insert) has no CLIPBOARD TEST:", CLIP not in a6)
    print("  final line breaks equal baseline:", breaks(a6) == breaks(before))
    fmt6 = fmt_fn("final")
    print("  final fmt:", fmt6)
    clip_ok("end of sequence")
    return True


# ------------------------------------------------------------------- Notepad
def flow_notepad():
    DIR.mkdir(parents=True, exist_ok=True)
    # a fresh file name every run: Windows 11 Notepad restores old tabs, and a restored
    # dirty copy of the same path would shadow the clean file on disk
    stamp = str(int(time.time()))
    doc = DIR / f"throwaway-lines-r6-{stamp}.txt"
    doc.write_bytes(b"Coda throwaway line one.\r\nCoda throwaway line two.\r\n")
    p = subprocess.Popen(["notepad.exe", str(doc)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    a = WindowsAdapter()
    auto = a._auto
    top, ok = bring_foreground(auto, doc.name, timeout=20)
    print("[notepad] window:", top.Name if top else None, "| foreground:", ok)
    if top is None or not ok:
        return
    hwnd = int(top.NativeWindowHandle)
    fields = find_writable(a, top)
    print("  writable fields:", [desc(f) for f in fields])
    if not fields:
        return
    fld = fields[0]
    fc = focus_field(a, fld)
    print("  rich:", a._is_rich_field(fc), "| class:", getattr(fc, "ClassName", None))
    print("  settled on our window:", settle(a, hwnd, fld))
    if safe_key(a, hwnd, fld, 0x23, 0x11):     # Ctrl+End: the user sits at the end
        time.sleep(0.3)
    try:
        run_sequence(a, hwnd, fld, "notepad", fmt_none, desc(fld))
    except FieldUnreadable as e:
        print("  FieldUnreadable:", e)
    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------------- Word
def flow_word(kind: str = "rich"):
    doc = DIR / ("throwaway-rich.docx" if kind == "rich" else "throwaway-plain.docx")
    if not doc.exists():
        print("throwaway doc missing; run scripts/win_make_throwaway.py first")
        return
    if word_running():
        print("[word] WINWORD.EXE is already running; not touching it.")
        return
    print(f"[word-{kind}] docx baseline format:", json.dumps(docx_format(doc)))
    p = subprocess.Popen([WORD_EXE, str(doc)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    a = WindowsAdapter()
    auto = a._auto
    top, ok = bring_foreground(auto, "throwaway-rich" if kind == "rich" else "throwaway-plain", timeout=15)
    print("[word] window:", top.Name if top else None, "| foreground:", ok)
    if top is None or not ok:
        return
    hwnd = int(top.NativeWindowHandle)
    app_pid = top.ProcessId
    fields = [f for f in find_writable(a, top)
              if getattr(f, "ControlTypeName", "") == "DocumentControl"]
    print("  document fields:", [desc(f) for f in fields])
    if not fields:
        return
    fld = fields[0]
    fc = focus_field(a, fld)
    if fc is None or getattr(fc, "ProcessId", None) != app_pid:
        print("  focus is not in Word; nothing touched")
        return

    def fmt(tag):
        if tag != "baseline" and safe_key(a, hwnd, fld, 0x53, 0x11):
            time.sleep(2.0)
        f = docx_format(doc)
        return {"tag": tag, "bold_runs": f["bold_runs"], "tables": f["tables"],
                "table_rows": f["table_rows"], "inline_shapes": f["inline_shapes"],
                "last_paragraph": f["paragraphs"][-1] if f["paragraphs"] else ""}

    print("  settled on our window:", settle(a, hwnd, fld))
    if safe_key(a, hwnd, fld, 0x23, 0x11):     # Ctrl+End: the user sits at the end
        time.sleep(0.3)
    run_sequence(a, hwnd, fld, f"word-{kind}", fmt, desc(fld))
    try:
        wp = top.GetWindowPattern()
        wp.Close()
    except Exception as e:
        print("  close error:", e)
    time.sleep(1.2)
    from windows_live_check import _click_dont_save
    print("  save dialog:", _click_dont_save(auto))
    time.sleep(1.0)
    if word_running():
        subprocess.run(["taskkill", "/PID", str(app_pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ----------------------------------------------------------- Chrome helpers
def launch_chrome(page, title_needle):
    profile = DIR / ("chrome-profile-r6-" + str(int(time.time())))
    subprocess.Popen([CHROME_EXE, "--user-data-dir=" + str(profile), "--no-first-run",
                      "--no-default-browser-check", "--new-window", page.as_uri()],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    a = WindowsAdapter()
    auto = a._auto
    top, ok = bring_foreground(auto, title_needle, timeout=25)
    print("  window:", top.Name if top else None, "| foreground:", ok)
    if top is None or not ok:
        kill_chrome_profile(profile)
        return None, None, None, profile, auto, a
    return top, ok, profile, profile, auto, a


def _pick_field(a, top, name_needle):
    fields = find_writable(a, top)
    print("  writable fields:", len(fields))
    for f in fields[:8]:
        print("   ", desc(f))
    for f in fields:
        if name_needle in (getattr(f, "Name", "") or "").lower():
            return f
    docs = [f for f in fields if getattr(f, "ControlTypeName", "") == "DocumentControl"]
    return docs[0] if docs else (fields[0] if fields else None)


def flow_web():
    page = DIR / "throwaway-web.html"
    if not page.exists():
        print("throwaway page missing; run scripts/win_make_throwaway.py first")
        return
    top, ok, profile, _, auto, a = launch_chrome(page, "Coda web editor")
    if top is None:
        return
    hwnd = int(top.NativeWindowHandle)
    app_pid = top.ProcessId
    print("[web] tab title before:", window_title(auto, "Coda web editor"))
    target = _pick_field(a, top, "throwaway web editor")
    if target is None:
        kill_chrome_profile(profile)
        return
    fc = focus_field(a, target)
    if fc is None or getattr(fc, "ProcessId", None) != app_pid:
        print("  focus is not in the Chrome window; nothing touched")
        kill_chrome_profile(profile)
        return
    print("  rich:", a._is_rich_field(fc), "| top class:", getattr(a._top(fc), "ClassName", None))
    print("  settled on our window:", settle(a, hwnd, target))
    if safe_key(a, hwnd, target, 0x23, 0x11):      # Ctrl+End
        time.sleep(0.3)

    def fmt(tag):
        title = window_title(auto, "Coda web editor") or ""
        info = {"tag": tag}
        if "bold=" in title:
            info["bold"] = "bold=1" in title
        if "divs=" in title:
            info["divs"] = title.split("divs=")[1].split(" ")[0]
        if "text=" in title:
            try:
                info["text"] = json.loads(title.split("text=", 1)[1].strip())
            except Exception:
                info["text"] = title.split("text=", 1)[1][:200]
        return info

    try:
        run_sequence(a, hwnd, target, "web editor", fmt, desc(target))
    except FieldUnreadable as e:
        print("  FieldUnreadable:", e)
    kill_chrome_profile(profile)


def flow_textbox():
    page = DIR / "throwaway-textbox.html"
    if not page.exists():
        print("throwaway page missing; run scripts/win_make_throwaway.py first")
        return
    top, ok, profile, _, auto, a = launch_chrome(page, "Coda web text box")
    if top is None:
        return
    hwnd = int(top.NativeWindowHandle)
    app_pid = top.ProcessId
    print("[textbox] tab title before:", window_title(auto, "Coda web text box"))
    target = _pick_field(a, top, "throwaway text box")
    if target is None:
        kill_chrome_profile(profile)
        return
    fc = focus_field(a, target)
    if fc is None or getattr(fc, "ProcessId", None) != app_pid:
        print("  focus is not in the Chrome window; nothing touched")
        kill_chrome_profile(profile)
        return
    print("  rich:", a._is_rich_field(fc), "| top class:", getattr(a._top(fc), "ClassName", None))
    print("  settled on our window:", settle(a, hwnd, target))
    if safe_key(a, hwnd, target, 0x23, 0x11):      # Ctrl+End
        time.sleep(0.3)

    def fmt(tag):
        title = window_title(auto, "Coda web text box") or ""
        info = {"tag": tag}
        if "lines=" in title:
            info["lines_in_title"] = title.split("lines=")[1].split(" ")[0]
        if "text=" in title:
            try:
                info["text"] = json.loads(title.split("text=", 1)[1].strip())
            except Exception:
                info["text"] = title.split("text=", 1)[1][:200]
        return info

    try:
        run_sequence(a, hwnd, target, "chrome text box", fmt, desc(target))
    except FieldUnreadable as e:
        print("  FieldUnreadable:", e)
    kill_chrome_profile(profile)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "word"
    clipboard_set(CLIP)
    print("clipboard set to CLIPBOARD TEST:", clipboard_get() == CLIP)
    {"word": flow_word, "word-plain": lambda: flow_word("plain"),
     "web": flow_web, "textbox": flow_textbox,
     "notepad": flow_notepad}[which]()
    print("FINAL clipboard still CLIPBOARD TEST:", clip_ok("final"))
