# Security Policy

## Reporting a vulnerability

- Open a **private** report through GitHub Security Advisories for this
  repository ("Report a vulnerability"). Do not open a public issue.
- We aim to acknowledge within 3 business days and to agree on a disclosure
  timeline with you. Safe-harbour: good-faith research that follows this policy
  will not be pursued.
- A machine-readable contact will be published at
  `/.well-known/security.txt` when the public site goes live.

## Supported versions

| Version | Supported |
|---|---|
| 0.7.x | yes |
| earlier | no |

## Design commitments (and what the code actually does)

- **Local only, except the speech-model download** — Coda's own code has no network
  calls and no telemetry. On first use of speech recognition (`coda-assistive listen`)
  `faster-whisper` downloads the chosen model from the Hugging Face Hub
  (`huggingface.co`, repositories `Systran/faster-whisper-<name>`, e.g.
  `Systran/faster-whisper-base.en`) into the local Hugging Face cache; it loads from the
  local cache first (`local_files_only=True`) and goes online only when the model is not
  cached. Coda sets `HF_HUB_DISABLE_TELEMETRY=1` before loading. No audio, field text,
  transcripts, settings or usage data are sent anywhere; after the model is cached,
  speech recognition runs offline. (yes)
- **Deterministic command layer** — closed grammar + allowlist; no model in the
  execute path; screen text is data, never instructions. (yes)
- **Destructive verbs need a spoken gate** — a verb-matched confirm word, 8 s TTL,
  any other speech cancels — then an **8-second hold** (`PendingHold`) cancelled by
  `undo the send` / `hold` / `stop` / `undo that`. The gate list covers common risky
  buttons wherever the word sits in the name (`Buy now`, `Place order`, `Yes, delete`,
  `Discard`, `Don't save`, `Empty trash`, `Clear all`, `Reset`, `Format`, `Overwrite`,
  `Replace all`, `Checkout`/`Check out`, `Sign out`, `Logout`, `Signout`, `Reply all`,
  `Log out`, `Deactivate`, `Unsubscribe`, `Cancel subscription`, `Approve`, `Accept`,
  `Agree`, `Confirm`, `Yes`, `OK`, `Transfer`, `Empty Recycle Bin`, `Move to trash`,
  `Install`, `Shut down`, `Restart`, …) wherever the word sits in the name. (yes)
- **Same-named buttons are never guessed** — controls that share a name inside one
  window are numbered (`Delete 1`, `Delete 2`; spoken numbers work: `delete two`),
  matching prefers the full spoken name (`Open in Chrome`, `Edit in browser`) and only
  then `name in <window>`; if more than one still matches Coda asks which one
  (`AmbiguousControl`; answer with `click delete 1` or `click delete in trash`). (yes)
- **The gate and the 8-second hold are tied to the actual button** — the control's
  stable identity (UI Automation RuntimeId on Windows, bus name + object path on Linux)
  is recorded with the gate and the hold and re-checked just before the click; if the
  button is missing or different (for example a row was inserted above it during the
  hold) the click is cancelled. Name and window are re-checked as well. (yes)
- **A paste fallback never replaces a rich document** — in a field with no usable
  ValuePattern only the new text (the delta over what the field already holds) is
  pasted at the cursor; an edit that would need replacing the whole document (which
  may have formatting, a table or a picture) is refused and says so. (yes)
- **Every write is read back** — Windows and Linux read the field after SetValue, an
  AT-SPI write or a paste; if the text did not arrive the reply is an error, never
  success. If the field did change but not to the expected text, the message says the
  field changed and shows what it reads now — it never says "Nothing was written".
  `\r\n`, `\r` and one trailing line break added by the app are treated as the same
  text, so undo still works and new text stays on the same line. (yes)
- **The field that was read is the field that is written** — focus moving re-reads the new
  field and never pastes old text into it; every edit re-reads the field first so
  hand-typed text is kept. (yes)
- **A field that could not be read is not empty** — unreadable fields (no focus, password,
  no text pattern) are refused: no dictation, correction, undo, `SetValue`, select-all or
  paste. (yes)
- **Clicks never rewrite the text field** — a click is always reported and recorded, even
  if focus moves or the window closes afterwards. (yes)
- **Password fields are invisible and unwritable** — UI Automation `IsPassword` /
  AT-SPI `password text` are unreadable (`FieldUnreadable`) and refused on every write
  path including the clipboard paste fallback; unidentified or unreadable fields are
  never written; the paste fallback saves and restores the clipboard and refuses when it
  holds non-text content. (yes)
- **No global keyboard hooks, no drivers, no DLL injection** — the switch is
  one `RegisterHotKey` toggle in a background message loop. (yes)
- **Journal is encrypted at rest with OS facilities** — Windows DPAPI per
  user; rolling 1-hour window; one-call wipe. On non-Windows the dev fallback
  is NOT encrypted and must not be shipped. (DPAPI on Windows only)
- **Audio stays in RAM** — microphone buffers are not written to disk; the
  optional faster-whisper model runs locally (downloaded once from Hugging Face on
  first use; see `docs/DATA_MAP.md`). (yes)
- **Least privilege** — standard user; no admin.

## Known limitations (v0.2)

- **Linux adapter is experimental** — AT-SPI text + named controls, the ACTIVE-window
  check, bus+path identity and read-back confirmed writes are implemented and
  unit-tested with a fake backend, and checked with throwaway text on Ubuntu 26.04
  (WSLg): GNOME Text Editor, Firefox and Thunderbird work for text fields; LibreOffice
  Writer's document text (role `paragraph`) is not readable/writable yet. Unicode
  insertion via IBus/Fcitx5, portal/libei clicks and packaging need more work — see
  `docs/PLATFORM_MATRIX.md`.
- Optional **speaker check / voiceprint** is not implemented (and must remain
  opt-in, off by default, local only, never a lockout path).
- Whisper-class models are not adapted to dysarthric speech; the transcript
  uncertainty flags come from word probability only.
- `coda-assistive listen --live` writes the whole field text back through UI Automation /
  the clipboard fallback. The field is re-read before every edit, hand-typed text is kept,
  the clipboard is restored after a paste, and a field that cannot be read is never
  written — still type into a field you own and keep `undo` handy.
- **Windows real apps (throwaway text)**: Notepad and Chrome work (read, append,
  replace via ValuePattern); Word works for reading and appending to a rich document
  (bold heading, table, picture) while a replace-everything edit is refused by design;
  Outlook compose: the window and Subject field work (read/write confirmed) but the
  body editor's paste was not confirmed in the test run — see `docs/PLATFORM_MATRIX.md`.
- Windows program signing: the Windows program is signed from v0.8.2
  and the installer from v0.9.0
  (`CODE_SIGNING_POLICY.md`); v0.8.1 and earlier are unsigned. Verify downloads against
  `SHA256SUMS.txt` on the release.

See `docs/THREAT_MODEL.md` for the full analysis.
