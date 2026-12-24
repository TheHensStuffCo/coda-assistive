# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.cli import run_demo


def test_demo_runs_clean():
    assert run_demo(verbose=False) == 0


def test_button_label_uses_the_platform_switch():
    from coda_assistive.ui.window import button_label
    assert "Ctrl+Alt+Shift+F12" in button_label(False, "Ctrl+Alt+Shift+F12")
    assert "coda-assistive toggle" in button_label(True, "coda-assistive toggle")


def test_run_ui_on_linux_starts_toggle_file_switch_and_shows_toggle_shortcut(monkeypatch):
    import sys
    import coda_assistive.cli as cli
    from coda_assistive import config as config_mod
    from coda_assistive import voice as voice_mod
    from coda_assistive.platform import linux as linux_mod
    from coda_assistive.platform import switch as switch_mod
    from coda_assistive.ui import window as window_mod

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(config_mod, "load_config",
                        lambda: {"model": "base.en", "hotkey": "ctrl+alt+shift+f12"})

    seen = {}

    class FakeWin:
        def __init__(self, **kw):
            seen["win"] = self
            seen["kw"] = kw
            self.statuses = []

        def status(self, text, state="idle"):
            self.statuses.append(text)

        def detail(self, text):
            pass

        def set_listening(self, listening):
            pass

        def run(self):
            seen["ran"] = True

    class FakeAdapter:
        pass

    class FakeToggle:
        def __init__(self, controller, path=None):
            seen["toggle"] = self

        def start(self):
            seen["toggle_started"] = True

        def stop(self):
            seen["toggle"] = None

    class DummyLoop:
        def __init__(self, *a, **k):
            self.listening = False

        def press(self):
            pass

        def release(self):
            pass

    monkeypatch.setattr(window_mod, "ControlWindow", FakeWin)
    monkeypatch.setattr(linux_mod, "LinuxAdapter", FakeAdapter)
    monkeypatch.setattr(switch_mod, "ToggleFileSwitch", FakeToggle)
    monkeypatch.setattr(voice_mod, "VoiceLoop", DummyLoop)
    monkeypatch.setattr(voice_mod, "SoundDeviceMic", lambda: object())
    monkeypatch.setattr(voice_mod, "FasterWhisperTranscriber", lambda **k: object())

    assert cli.run_ui() == 0
    assert seen.get("ran") is True
    assert seen.get("toggle_started") is True
    assert "coda-assistive toggle" in seen["kw"].get("switch_label", "")
    text = " ".join(seen["win"].statuses).lower()
    assert "coda-assistive toggle" in text
