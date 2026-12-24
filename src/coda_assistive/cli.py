# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Command line entry point: `coda-assistive demo`, `coda-assistive repl`, `coda-assistive version`."""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .app import CodaApp
from .platform.sim import SimAdapter

# The golden path in one session: say it, fix it, send it, undo it.
DEMO_STEPS: list[tuple[str | None, list[str] | None]] = [
    ("dear doctor patel comma i need to reschedule my follow up appointment from there office to next tuesday period",
     ["there"]),
    ("make that their", None),
    ("change next tuesday to monday", None),
    ("read that back", None),
    ("click send", None),
    ("hold", None),
    ("click send", None),
    ("send it", None),
    ("undo the send", None),
    ("click send", None),
    ("confirm send", None),
    (None, None),   # nine seconds pass: the held send fires
    ("undo the send", None),
    ("what can i click here", None),
    ("select the paragraph about the appointment", None),
    ("turn that into bullets", None),
    ("undo that", None),
    ("go to the subject field", None),
]

EXPECTED_FINAL = (
    "Dear doctor patel, I need to reschedule my follow up appointment "
    "from their office to monday."
)


def render(app: CodaApp) -> str:
    """Render the field, wrapping provisional (open) spans in [[ ]]."""
    t = app.doc.text
    for s in sorted(app.doc.open_spans(), key=lambda s: s.end, reverse=True):
        t = t[:s.end] + "]]" + t[s.end:]
        t = t[:s.start] + "[[" + t[s.start:]
    return t


class DemoClock:
    """Deterministic clock for the scripted demo (1 s per step)."""

    def __init__(self, t: float = 0.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float = 1.0) -> None:
        self.t += seconds


def run_demo(verbose: bool = True) -> int:
    adapter = SimAdapter()
    clock = DemoClock()
    app = CodaApp(adapter, clock=clock)
    for utt, uncertain in DEMO_STEPS:
        clock.advance(1.0)
        if utt is None:
            clock.advance(9.0)
            for m in app.tick():
                if verbose:
                    print()
                    print("> (9 seconds pass)")
                    print(f"  coda-assistive [{m.kind}]: {m.message}")
            continue
        resp = app.handle(utt, uncertain)
        if verbose:
            print()
            print("> " + utt)
            print(f"  coda-assistive [{resp.kind}]: {resp.message}")
            print("  doc: " + render(app))
            for m in app.deliveries:
                print(f"  coda-assistive [{m.kind}]: {m.message}")
        app.deliveries.clear()
    final = app.doc.text
    assert final == EXPECTED_FINAL, final
    assert adapter.sent == [], "the send should have been undone"
    assert adapter.focused == "Subject"
    assert app.corrections == [("there", "their"), ("next tuesday", "monday")], app.corrections
    if verbose:
        print()
        print("OK - demo assertions passed.")
        print("Final text: " + final)
        print("Actions: " + " | ".join(a.description for a in app.history.actions()))
    return 0


def run_repl(live: bool = False) -> int:
    if live and sys.platform == "win32":
        from .platform.windows import WindowsAdapter
        adapter = WindowsAdapter()
        print("Live mode: put the cursor in a text field first (UI Automation reads the focused control).")
    elif live and sys.platform.startswith("linux"):
        from .platform.linux import LinuxAdapter
        adapter = LinuxAdapter()
        print("Live mode (Linux/AT-SPI): put the cursor in a text field first "
              f"(adapter available: {adapter.available}).")
    else:
        adapter = SimAdapter()
        print("Simulated field. Type an utterance and press Enter ('quit' to exit).")
    app = CodaApp(adapter)
    while True:
        try:
            line = input("> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if line.strip().lower() in ("quit", "exit"):
            break
        if not line.strip():
            continue
        try:
            r = app.handle(line)
            print(f"  coda-assistive [{r.kind}]: {r.message}")
            print("  doc: " + render(app))
        except Exception as e:  # keep the loop alive on any adapter error
            print(f"  coda-assistive: error: {e}")
    return 0


def run_listen(model: str | None = None, sim: bool = False) -> int:
    if not model:
        from .config import load_config
        model = load_config()["model"]
    """Microphone + local speech recognition + switch. Press the switch to talk (or Enter)."""
    from .platform.switch import SwitchController
    from .voice import FasterWhisperTranscriber, SoundDeviceMic, VoiceLoop

    live = not sim
    if live and sys.platform == "win32":
        from .platform.windows import WindowsAdapter
        adapter = WindowsAdapter()
    elif live and sys.platform.startswith("linux"):
        from .platform.linux import LinuxAdapter
        adapter = LinuxAdapter()
    else:
        adapter = SimAdapter()

    app = CodaApp(adapter)
    loop = VoiceLoop(app, SoundDeviceMic(), FasterWhisperTranscriber(model=model),
                     on_response=lambda r: print(f"  coda-assistive [{r.kind}]: {r.message}"))
    controller = SwitchController(on_start=loop.press, on_stop=loop.release)

    switch = None
    if live and sys.platform == "win32":
        from .platform.switch import HotkeySwitch
        switch = HotkeySwitch(controller)
        try:
            switch.start()
            print("Coda Assistive is listening. Switch hotkey: Ctrl+Alt+Shift+F12 (toggle). Enter also toggles. Ctrl+C quits.")
        except OSError as e:
            switch = None
            print(f"Switch hotkey unavailable ({e}); press Enter to start/stop recording. Ctrl+C quits.")
    elif live and sys.platform.startswith("linux"):
        from .platform.switch import ToggleFileSwitch, default_toggle_path
        switch = ToggleFileSwitch(controller)
        switch.start()
        print("Coda Assistive is listening. Bind a desktop shortcut to: coda-assistive toggle  "
              f"(watching {default_toggle_path()}). Enter also toggles. Ctrl+C quits.")
    else:
        print("Simulated field. Press Enter to start and Enter again to stop. Ctrl+C quits.")

    try:
        while True:
            input()
            if loop.listening:
                loop.release()
            else:
                loop.press()
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        if switch is not None:
            switch.stop()
    return 0


def _hide_own_console() -> None:
    """When CodaAssistive.exe is double-clicked, Windows gives it its own console window - hide it."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        hwnd = k32.GetConsoleWindow()
        if not hwnd:
            return
        buf = (ctypes.c_uint * 4)()
        if k32.GetConsoleProcessList(buf, 4) == 1:  # only our own process owns this console
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def run_ui(model: str | None = None, sim: bool = False) -> int:
    """Open the Coda Assistive window (also what a double-click on CodaAssistive.exe does)."""
    import threading

    from .config import load_config, parse_hotkey, save_config
    from .platform.switch import SwitchController
    from .ui.window import ControlWindow
    from .voice import FasterWhisperTranscriber, SoundDeviceMic, VoiceLoop

    _hide_own_console()
    cfg = load_config()
    if not model:
        model = cfg["model"]
    live = not sim
    on_linux = live and sys.platform.startswith("linux")
    if live and sys.platform == "win32":
        from .platform.windows import WindowsAdapter
        adapter = WindowsAdapter()
    elif live and sys.platform.startswith("linux"):
        from .platform.linux import LinuxAdapter
        adapter = LinuxAdapter()
    else:
        adapter = SimAdapter()

    app = CodaApp(adapter)
    box: dict = {}
    loop = VoiceLoop(app, SoundDeviceMic(), FasterWhisperTranscriber(model=model),
                     on_response=lambda r: box["win"].detail(f"[{r.kind}] {r.message}"))
    hotkey = {"switch": None}

    def on_start() -> None:
        try:
            loop.press()
        except Exception as e:
            box["win"].status(f"Microphone unavailable: {e}", "error")
            return
        box["win"].set_listening(True)
        box["win"].status("Listening \u2014 speak, then press the switch again.", "listening")

    def on_stop() -> None:
        box["win"].set_listening(False)
        box["win"].status("Transcribing\u2026", "gate")

        def work() -> None:
            try:
                loop.release()
            except Exception as e:
                box["win"].detail(f"error: {e}")
            box["win"].status("Ready \u2014 press the switch (or Enter) to talk.", "idle")

        threading.Thread(target=work, daemon=True).start()

    controller = SwitchController(on_start=on_start, on_stop=on_stop)

    def close() -> None:
        sw = hotkey["switch"]
        if sw is not None:
            sw.stop()
        if loop.listening:
            try:
                loop.release()
            except Exception:
                pass

    def save_settings(new_cfg: dict) -> None:
        save_config(new_cfg)
        win.status("Settings saved \u2014 close and reopen the window to apply.", "idle")

    win = ControlWindow(on_toggle=controller.press, on_close=close, on_save_settings=save_settings,
                        switch_label="coda-assistive toggle" if on_linux else "Ctrl+Alt+Shift+F12")
    box["win"] = win
    if on_linux:
        win.status("Ready \u2014 press your toggle shortcut (coda-assistive toggle) or Enter to talk.", "idle")
    else:
        win.status("Ready \u2014 press the switch (or Enter) to talk.", "idle")

    if live and sys.platform == "win32":
        from .platform.switch import HotkeySwitch
        try:
            mods, vk = parse_hotkey(cfg["hotkey"])
            switch = HotkeySwitch(controller, vk=vk, modifiers=mods)
        except ValueError:
            switch = HotkeySwitch(controller)
        try:
            switch.start()
            hotkey["switch"] = switch
        except OSError as e:
            win.status(f"Ready \u2014 press Enter or the button (hotkey unavailable: {e}).", "idle")
    elif on_linux:
        from .platform.switch import ToggleFileSwitch
        switch = ToggleFileSwitch(controller)
        try:
            switch.start()
            hotkey["switch"] = switch
        except OSError as e:
            win.status(f"Ready \u2014 press Enter or the button (switch unavailable: {e}).", "idle")

    win.run()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="coda-assistive", description="Coda Assistive - voice input and editing layer")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("demo", help="run the scripted 30-second session (simulated field)")
    u = sub.add_parser("ui", help="open the Coda Assistive window (what a double-click does)")
    u.add_argument("--model", default=None, help="faster-whisper model (tiny.en, base.en, small.en, medium.en)")
    r = sub.add_parser("repl", help="talk to Coda Assistive in a simulated field")
    r.add_argument("--live", action="store_true", help="use the real Windows adapter (UI Automation)")
    l = sub.add_parser("listen", help="microphone + local speech recognition + switch")
    l.add_argument("--model", default=None, help="faster-whisper model (tiny.en, base.en, small.en, medium.en)")
    l.add_argument("--sim", action="store_true", help="use the simulated field (safe test)")
    c = sub.add_parser("config", help="show or change settings (speech model, switch hotkey)")
    c.add_argument("--model", default=None, help="faster-whisper model (tiny.en, base.en, small.en, medium.en)")
    c.add_argument("--hotkey", default=None, help="Windows switch hotkey, e.g. ctrl+alt+shift+f12")
    t = sub.add_parser("toggle", help="toggle the mic of a running `coda-assistive listen` (bind a desktop shortcut to this)")
    t.add_argument("--path", default=None)
    sub.add_parser("version")
    args = p.parse_args(argv)
    if args.cmd is None:
        return run_ui()
    if args.cmd == "demo":
        return run_demo()
    if args.cmd == "ui":
        return run_ui(model=args.model)
    if args.cmd == "repl":
        return run_repl(live=args.live)
    if args.cmd == "listen":
        return run_listen(model=args.model, sim=args.sim)
    if args.cmd == "config":
        from .config import config_path, load_config, parse_hotkey, save_config
        cfg = load_config()
        changed = False
        if args.model:
            cfg["model"] = args.model.strip()
            changed = True
        if args.hotkey:
            hk = args.hotkey.strip().lower()
            try:
                parse_hotkey(hk)
            except ValueError as e:
                print(f"coda-assistive: invalid hotkey: {e}")
                return 2
            cfg["hotkey"] = hk
            changed = True
        if changed:
            save_config(cfg)
        print(f"config file: {config_path()}")
        for k in ("model", "hotkey"):
            print(f"  {k} = {cfg[k]}")
        return 0
    if args.cmd == "toggle":
        from .platform.switch import send_toggle
        print(send_toggle(args.path))
        return 0
    if args.cmd == "version":
        print(__version__)
        return 0
    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
