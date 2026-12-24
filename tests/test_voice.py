# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.app import CodaApp
from coda_assistive.platform.sim import SimAdapter
from coda_assistive.voice import MockTranscriber, Transcript, VoiceLoop


class FakeMic:
    def __init__(self, audio="AUDIO"):
        self.audio = audio
        self.started = 0
        self.stopped = 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1
        return self.audio


def test_push_to_talk_roundtrip():
    app = CodaApp(SimAdapter())
    mic = FakeMic()
    tr = MockTranscriber([Transcript("dear doctor patel comma hello period")])
    loop = VoiceLoop(app, mic, tr)
    loop.press()
    assert loop.listening and mic.started == 1
    resp = loop.release()
    assert not loop.listening and mic.stopped == 1 and tr.calls == 1
    assert resp.kind == "ok"
    assert app.doc.text == "Dear doctor patel, hello."


def test_empty_audio_and_empty_transcript():
    app = CodaApp(SimAdapter())
    loop = VoiceLoop(app, FakeMic(None), MockTranscriber())
    loop.press()
    r = loop.release()
    assert r.kind == "error" and "Didn't catch that" in r.message

    loop2 = VoiceLoop(app, FakeMic("A"), MockTranscriber([Transcript("   ")]))
    loop2.press()
    r = loop2.release()
    assert r.kind == "error"


def test_uncertain_words_reach_the_fixer():
    app = CodaApp(SimAdapter())
    tr = MockTranscriber([
        Transcript("i need to go there now period", uncertain=["there"]),
        Transcript("make that their"),
    ])
    loop = VoiceLoop(app, FakeMic(), tr)
    loop.press()
    loop.release()
    assert app.doc.text == "I need to go there now."
    loop.press()
    loop.release()
    assert app.doc.text == "I need to go their now."


def test_responses_are_emitted():
    seen = []
    app = CodaApp(SimAdapter())
    loop = VoiceLoop(app, FakeMic(), MockTranscriber([Transcript("hello")]), on_response=seen.append)
    loop.press()
    loop.release()
    assert seen and seen[-1].kind == "ok"


def test_cached_model_is_loaded_locally_first_and_makes_no_network_request(monkeypatch):
    import socket
    import sys
    import types

    calls = []

    class FakeModel:
        def __init__(self, name, device=None, compute_type=None, local_files_only=False, **kw):
            calls.append({"name": name, "local_files_only": local_files_only})
            if not local_files_only:
                raise AssertionError("network download attempted for a cached model")

    def no_network(*a, **k):
        raise AssertionError("network socket created")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    from coda_assistive.voice import FasterWhisperTranscriber
    tr = FasterWhisperTranscriber(model="base.en")
    model = tr._load()
    assert isinstance(model, FakeModel)
    assert calls == [{"name": "base.en", "local_files_only": True}]


def test_missing_model_goes_online_only_after_local_lookup_fails(monkeypatch):
    import sys
    import types

    calls = []

    class FakeModel:
        def __init__(self, name, device=None, compute_type=None, local_files_only=False, **kw):
            calls.append(local_files_only)
            if local_files_only:
                raise OSError("not found in the local cache")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    from coda_assistive.voice import FasterWhisperTranscriber
    tr = FasterWhisperTranscriber(model="tiny.en")
    model = tr._load()
    assert isinstance(model, FakeModel)
    assert calls == [True, False]
