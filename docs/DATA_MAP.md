# Data map (v0.2)

## Principles

- **Local, except the first-use speech-model download.** Coda's own code has no network
  code, no telemetry and no cloud. On first use of speech recognition
  (`coda-assistive listen`) `faster-whisper` downloads the chosen model from the
  Hugging Face Hub (`huggingface.co`, repositories `Systran/faster-whisper-<name>`,
  e.g. `Systran/faster-whisper-base.en`) into the local Hugging Face cache. It is loaded
  from the local cache first (`local_files_only=True`) and Coda only goes online when
  the model is not cached yet. Coda sets
  `HF_HUB_DISABLE_TELEMETRY=1` before loading. No audio, field text, transcripts,
  settings or usage data are sent anywhere.
- **Nothing stored unless there is a feature that needs it.**
- **Uncertainty is shown, never guessed.**
- **No encryption claim where none exists.**

## What exists in v0.2

| Data | Where | Retention | Protection | Notes |
|---|---|---|---|---|
| Text in the current field | Memory (`Doc`) | Session | — | Read from the focused control via UI Automation / AT-SPI; re-read before every edit and whenever focus moves; an unreadable field is refused, never treated as empty; every write is read back to confirm the text arrived; written back only when you act (never after a click). Line endings and one trailing line break are normalised for comparison only (the field itself is never rewritten with them). |
| Action history | Memory (`History`, last 50) | Session | — | `Action.description` is plain language; used for undo. |
| Correction pairs ("pronunciation book") | Memory (`CodaApp.corrections`) | Session | — | `(heard, intended)` tuples. Persisting/training is a later milestone and must stay local + opt-in. |
| Microphone audio | RAM only (`SoundDeviceMic` chunks) | Until transcribed | — | Never written to disk. Recorded only while the switch is on. |
| Transcript + low-confidence words | Memory (`Transcript`) | Session | — | From local `faster-whisper`; the model file is cached by the library on your PC. |
| Speech model files | Hugging Face cache on the PC (`~/.cache/huggingface/hub` or `%USERPROFILE%\.cache\huggingface\hub`) | Until you delete them | — | Downloaded once on first use of `listen` from the Hugging Face Hub (`huggingface.co`, repository `Systran/faster-whisper-<name>`, e.g. `Systran/faster-whisper-base.en`) only when the local cache does not have the model (loaded with `local_files_only=True` first). Coda disables Hugging Face Hub telemetry (`HF_HUB_DISABLE_TELEMETRY=1`) and Xet before loading. The download request itself reaches Hugging Face (IP address, user agent); no audio, field text, transcript or account data is sent. After that, recognition runs offline. |
| Journal | Only if a `Journal` is attached to `CodaApp` | Rolling 1 hour, `max_entries` cap | DPAPI (Windows); `NullProtector` on other platforms = **dev only** | The CLI does not create a journal by default. |
| Settings | `%APPDATA%\CodaAssistive\config.json` (Windows) or `~/.config/coda-assistive/config.json` | Until changed | — | Speech model and Windows switch hotkey only (`config.py`). The Windows uninstaller asks whether to delete this and the speech models Coda can download; the default is to keep them. |
| Screen content | Focused control only, at command time | Not stored beyond the journal line | — | `IsPassword` / password-role fields are unreadable (`FieldUnreadable`) and unwritable; unidentified or unreadable fields are neither read nor written; no screenshots. |
| Clipboard (Windows paste fallback) | Windows clipboard | Only during a fallback write | Saved and restored in the same call | Used only for an identified, readable, non-password field: the new words at the cursor, or the replacement for one verified selected range (which is read back before pasting/deleting); never select-all / never a whole-document replacement; refused (nothing written) when the clipboard holds non-text content or another app changed it first; restored only if still Coda's words. |

## Never in the repo

- Participant recordings, study transcripts, evaluation corpora.
- Signing keys, API tokens, store credentials.
- Any real user's voice model or journal.
