# SPDX-License-Identifier: AGPL-3.0-only
import sys

import pytest

from coda_assistive.core.journal import Journal, NullProtector, WindowsDPAPI


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_append_and_entries(tmp_path):
    c = Clock()
    j = Journal(path=tmp_path / "j.bin", protector=NullProtector(), clock=c)
    j.append("action", "inserted 2 words")
    c.t += 60
    j.append("action", "sent")
    assert [e["text"] for e in j.entries()] == ["inserted 2 words", "sent"]
    j2 = Journal(path=tmp_path / "j.bin", protector=NullProtector(), clock=c)
    assert [e["text"] for e in j2.entries()] == ["inserted 2 words", "sent"]


def test_rolling_window(tmp_path):
    c = Clock()
    j = Journal(path=tmp_path / "j.bin", protector=NullProtector(), clock=c, max_age_hours=1.0)
    j.append("action", "old")
    c.t += 1800
    j.append("action", "mid")
    c.t += 2000
    j.append("action", "new")
    assert [e["text"] for e in j.entries()] == ["mid", "new"]
    assert [e["text"] for e in j.entries(since_hours=0.1)] == ["new"]


def test_wipe(tmp_path):
    p = tmp_path / "j.bin"
    j = Journal(path=p, protector=NullProtector())
    j.append("action", "x")
    assert p.exists()
    j.wipe()
    assert not p.exists() and j.entries() == []


def test_corrupt_file_does_not_crash(tmp_path):
    p = tmp_path / "j.bin"
    p.write_bytes(b"not a journal")
    j = Journal(path=p, protector=NullProtector())
    assert j.entries() == []


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_windows_dpapi_roundtrip():
    p = WindowsDPAPI()
    blob = p.protect(b"secret text")
    assert blob != b"secret text"
    assert p.unprotect(blob) == b"secret text"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_journal_encrypted_on_disk(tmp_path):
    p = tmp_path / "j.bin"
    j = Journal(path=p)  # default protector = DPAPI on Windows
    j.append("action", "hello")
    raw = p.read_bytes()
    assert b"hello" not in raw
    j2 = Journal(path=p)
    assert [e["text"] for e in j2.entries()] == ["hello"]
