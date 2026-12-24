# SPDX-License-Identifier: AGPL-3.0-only
import sys
import time

import pytest

from coda_assistive.platform.switch import SwitchController


def test_toggle_semantics():
    events = []
    c = SwitchController(lambda: events.append("start"), lambda: events.append("stop"))
    c.press()
    c.press()
    c.press()
    assert events == ["start", "stop", "start"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only switch")
def test_hotkey_switch_starts_and_stops():
    from coda_assistive.platform.switch import HotkeySwitch
    events = []
    c = SwitchController(lambda: events.append("start"), lambda: events.append("stop"))
    sw = HotkeySwitch(c)
    try:
        sw.start()
    except OSError as e:
        pytest.skip(f"hotkey unavailable in this session: {e}")
    sw.stop()


def test_toggle_file_switch(tmp_path):
    from coda_assistive.platform.switch import ToggleFileSwitch, send_toggle
    events = []
    c = SwitchController(lambda: events.append("start"), lambda: events.append("stop"))
    path = str(tmp_path / "coda-assistive.toggle")
    sw = ToggleFileSwitch(c, path=path, poll=0.01)
    sw.start()
    try:
        time.sleep(0.05)
        send_toggle(path)
        deadline = time.time() + 2
        while not events and time.time() < deadline:
            time.sleep(0.02)
        assert events == ["start"]
        send_toggle(path)
        deadline = time.time() + 5
        while len(events) < 2 and time.time() < deadline:
            time.sleep(0.02)
        assert events == ["start", "stop"]
    finally:
        sw.stop()
