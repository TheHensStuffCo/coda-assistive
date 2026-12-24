# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Voice pipeline: microphone capture + local speech recognition + push-to-talk loop.

Optional dependencies (imported lazily, never required for the core tests):
  * sounddevice  - microphone capture (PortAudio)
  * faster-whisper - local speech recognition (CTranslate2), runs fully offline
                     once the model is cached on the PC.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .app import CodaApp, Response


def read_wav_mono16k(path) -> "object":
    """Load a PCM WAV file as a float32 mono 16 kHz numpy array (stdlib `wave` decoder)."""
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw == 2:
        data = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype="<i4").astype("float32") / 2147483648.0
    elif sw == 1:
        data = (np.frombuffer(raw, dtype="u1").astype("float32") - 128.0) / 128.0
    else:
        raise ValueError(f"unsupported sample width: {sw}")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if sr != 16000 and data.size:
        n = int(round(data.size * 16000 / sr))
        idx = np.linspace(0, data.size - 1, n).astype("int64")
        data = data[idx]
    return data.astype("float32")


@dataclass
class Transcript:
    text: str
    uncertain: list[str] = field(default_factory=list)   # low-confidence words (reported, never guessed)
    language: str = "en"
    duration: float = 0.0


class Transcriber(Protocol):
    def transcribe(self, audio) -> Transcript: ...


class MockTranscriber:
    """Scripted transcriber for tests and `coda-assistive listen --mock`."""

    def __init__(self, queue: list[Transcript] | None = None):
        self.queue: list[Transcript] = list(queue or [])
        self.calls = 0

    def push(self, text: str, uncertain: list[str] | None = None) -> None:
        self.queue.append(Transcript(text=text, uncertain=list(uncertain or [])))

    def transcribe(self, audio) -> Transcript:
        self.calls += 1
        return self.queue.pop(0) if self.queue else Transcript("")


class FasterWhisperTranscriber:
    """Local Whisper via faster-whisper. Audio: float32 mono numpy array @ 16 kHz."""

    def __init__(self, model: str = "base.en", device: str = "cpu", compute_type: str = "int8",
                 language: str = "en", uncertain_below: float = 0.55):
        self.model_name = model
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.uncertain_below = uncertain_below
        self._model = None

    # very short / very common words are noisy at low confidence; never flag them as "uncertain"
    _UNCERTAIN_IGNORE = {"the", "a", "an", "and", "or", "to", "of", "in", "on", "at", "is", "it",
                         "i", "you", "we", "he", "she", "they", "this", "that", "for",
                         "dr", "mr", "mrs", "ms"}

    def _load(self):
        if self._model is None:
            import logging
            import os

            # quiet, private downloads: no Hugging Face telemetry, no symlink/xet warnings
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
            logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
            from faster_whisper import WhisperModel  # lazy optional dependency
            try:
                # Use the local cache only: a cached model never touches the network.
                self._model = WhisperModel(self.model_name, device=self.device,
                                           compute_type=self.compute_type, local_files_only=True)
            except Exception:
                # The model is not cached yet: only now download it from the Hugging Face Hub.
                self._model = WhisperModel(self.model_name, device=self.device,
                                           compute_type=self.compute_type, local_files_only=False)
        return self._model

    def transcribe(self, audio) -> Transcript:
        model = self._load()
        if isinstance(audio, (str, Path)):
            audio = read_wav_mono16k(audio)
        segments, info = model.transcribe(audio, language=self.language, word_timestamps=True,
                                          vad_filter=True, beam_size=1)
        words: list[str] = []
        uncertain: list[str] = []
        for seg in segments:
            for w in (getattr(seg, "words", None) or []):
                token = (w.word or "").strip()
                if not token:
                    continue
                words.append(token)
                if getattr(w, "probability", 1.0) < self.uncertain_below:
                    bare = token.strip(".,!?;:\"'")
                    if (len(bare) >= 3 and bare.lower() not in self._UNCERTAIN_IGNORE
                            and bare not in uncertain):
                        uncertain.append(bare)
        return Transcript(text=" ".join(words), uncertain=uncertain, language=self.language,
                          duration=float(getattr(info, "duration", 0.0) or 0.0))


class MicSource(Protocol):
    def start(self) -> None: ...
    def stop(self): ...   # -> audio buffer (or None)


class SoundDeviceMic:
    """Records from the default microphone while the switch is held / toggled on."""

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self._stream = None
        self._chunks: list = []

    def start(self) -> None:
        import sounddevice as sd  # lazy optional dependency
        self._chunks = []

        def cb(indata, frames, time_info, status):  # noqa: ARG001
            self._chunks.append(indata.copy())

        self._stream = sd.InputStream(samplerate=self.sample_rate, channels=1, dtype="float32", callback=cb)
        self._stream.start()

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
        if not self._chunks:
            return None
        import numpy as np
        audio = np.concatenate(self._chunks, axis=0).reshape(-1).astype("float32")
        self._chunks = []
        return audio


class VoiceLoop:
    """Push-to-talk controller: press -> record, release -> transcribe -> CodaApp.handle."""

    def __init__(self, app: CodaApp, mic, transcriber, on_response=None):
        self.app = app
        self.mic = mic
        self.transcriber = transcriber
        self.on_response = on_response
        self.listening = False
        self.last_response: Response | None = None

    def press(self) -> None:
        if self.listening:
            return
        self.listening = True
        self.mic.start()

    def release(self) -> Response | None:
        if not self.listening:
            return None
        self.listening = False
        audio = self.mic.stop()
        if audio is None or getattr(audio, "size", 1) == 0:
            return self._emit(Response("Didn't catch that. Say it again.", "error"))
        tr = self.transcriber.transcribe(audio)
        if not (tr.text or "").strip():
            return self._emit(Response("Didn't catch that. Say it again.", "error"))
        resp = self.app.handle(tr.text, uncertain=tr.uncertain or None)
        self._emit(resp)
        for m in self.app.tick():
            self._emit(m)
        return resp

    def _emit(self, r: Response) -> Response:
        self.last_response = r
        if self.on_response is not None:
            self.on_response(r)
        return r
