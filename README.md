# Coda Assistive

**Zero keystrokes. Zero clicks. One switch.**

Coda Assistive is a free, open source project created and maintained by Michael Robinson, who publishes it as The HensStuff Co.

Coda Assistive is a local-first voice input and editing layer for people with intact
cognition and limited dexterity (for example after a stroke). Say it, see it land,
fix it by voice, undo anything.

> **Early preview (v0.9; the Windows program is signed from v0.8.2).** Interfaces may change. Formerly named "Coda";
> renamed to **Coda Assistive** in v0.5.0 (there is an unrelated product at coda.io).
> Windows is the primary platform; **Linux support is experimental** (see Platform below).
> Signing details: [`CODE_SIGNING_POLICY.md`](CODE_SIGNING_POLICY.md).

## What works today (v0.9)

| Verb | Implemented | Notes |
|---|---|---|
| **Talk** | Microphone capture (`sounddevice`) + local speech recognition (`faster-whisper`; downloads its model from the Hugging Face Hub on **first use**, offline once cached) via `coda-assistive listen`; push-to-talk through a single switch (`RegisterHotKey` toggle on Windows — **no keyboard hooks**; `coda-assistive toggle` + a desktop shortcut on Linux) or Enter. Dictation normalises spoken punctuation / e-mail / digit runs; text lands **provisional** with low-confidence words flagged (never guessed). | `coda-assistive listen [--model base.en] [--sim]` — `--sim` uses the simulated field. |
| **Fix** | `make that their`, `change X to Y`, `scratch that`, `say that again`, `keep that`, `unsettle that`, `select the paragraph about …` / `the word Kestrel` / `the sentence above …`, `capitalize that`, `turn that into bullets`, offline `shorten` / `polish` / `polite`. Every correction is remembered in the pronunciation book. | Rewrite ops are deterministic local heuristics (`core/rewrite.py`). |
| **Act** | Named controls: `click send`, `what can i click here`, `go to the subject field`. Risky buttons open a **spoken gate**: `send`, `delete`, `pay`, `buy`, `order`, `transfer`, `sign out`, `log out`, `discard`, `don't save`, `empty trash`, `clear`, `clear all`, `reset`, `format`, `overwrite`, `replace`, `replace all`, `checkout` / `check out`, `deactivate`, `unsubscribe`, `cancel subscription`, `approve`, `accept`, `agree`, `confirm`, `yes`, `ok`, `logout`, `signout`, `reply all`, `empty recycle bin`, `move to trash`, `install`, `shut down`, `restart`, `submit`, `purchase`, `post`, `publish`, `close`, `remove`, `erase`, `uninstall`, `quit` — wherever the word sits in the button name (`Yes, delete` is a delete). A confirmed action is **held for 8 seconds** before it fires — `undo the send` / `hold` pulls it back. The gate and the hold are tied to the button's identity (UI Automation RuntimeId / AT-SPI bus name + object path) and re-checked just before the click; if it is missing or different the click is cancelled. Same-named buttons in one window are numbered (`Delete 1`, `Delete 2`; spoken numbers work: `click delete two`); full names like `Open in Chrome` match as a whole before `in <window>` is read as a window; if still ambiguous Coda asks which one. Before any click it re-checks the button's name and window. | Windows: UI Automation tree walk of the focused window. Linux: AT-SPI (`linux.py`). |
| **Undo** | `undo that`, `undo the send`, `redo`. Every action is a plain-language line in the history; DPAPI-encrypted rolling journal (`core/journal.py`). | "Recover the last hour" is the journal's `entries(since_hours=1)`. |

### Download

- **Releases:** https://github.com/TheHensStuffCo/coda-assistive/releases —
  - `coda-assistive-0.9.0-windows-x64-setup.exe` — the Windows installer, the easiest choice.
    It installs Coda Assistive for you only (no administrator needed), adds it to the Start
    menu and, if you like, the desktop. Run a newer installer to update. Remove it in Windows
    Settings, under Apps; it asks whether to remove your settings and the speech model too.
  - `coda-assistive-0.9.0-windows-x64.zip` — the same Windows program without an installer:
    one-file `CodaAssistive.exe` (CLI, UI
    Automation adapter, microphone + faster-whisper). Unzip and double-click `CodaAssistive.exe`:
    the Coda Assistive window opens (Enter or Ctrl+Alt+Shift+F12 starts/stops talking).
    Command line: `CodaAssistive.exe demo | repl | listen | toggle | config | version`. Settings (speech model, hotkey): the Settings… button in the window, or `coda-assistive config --model small.en --hotkey ctrl+alt+f9` (%APPDATA%\CodaAssistive\config.json).
  - `coda_assistive-0.9.0-py3-none-any.whl` (Python >= 3.12) and the source tarball,
  - `SHA256SUMS.txt` — check every download against it. Each release file also has a
    GitHub build record — see [`CODE_SIGNING_POLICY.md`](CODE_SIGNING_POLICY.md).
- pip: `python -m pip install coda_assistive-0.9.0-py3-none-any.whl`, then `coda-assistive demo`.
- The Windows program is signed from v0.8.2, and the installer from v0.9.0 — see [`CODE_SIGNING_POLICY.md`](CODE_SIGNING_POLICY.md).

### Quickstart

```powershell
# from the repo root
python -m venv .venv
.venv\Scripts\python -m pip install pytest
# optional, Windows live adapter:
.venv\Scripts\python -m pip install uiautomation
# optional, microphone + local speech recognition:
.venv\Scripts\python -m pip install sounddevice faster-whisper

$env:PYTHONPATH = "src"
.venv\Scripts\python scripts\demo.py             # the scripted golden-path session
.venv\Scripts\python -m coda_assistive repl                # talk to the simulated field
.venv\Scripts\python -m coda_assistive repl --live         # real focused control via UI Automation
.venv\Scripts\python -m coda_assistive listen --sim        # mic + local ASR + switch, simulated field
.venv\Scripts\python -m pytest -q                # 294 tests

# Linux (or WSL Ubuntu): python3 -m pip install PyGObject (or apt python3-gi gir1.2-atspi-2.0)
#   coda-assistive listen            -> AT-SPI adapter, switch via `coda-assistive toggle` bound to a desktop shortcut
```

### The golden path (scripted demo, excerpt)

```
> dear doctor patel comma i need to reschedule my follow up appointment from there office to next tuesday period
  coda-assistive [ok]: Inserted 17 words.
  doc: [[Dear doctor patel, I need to reschedule my follow up appointment from there office to next tuesday.]]
> make that their
  coda-assistive [ok]: Changed "there" to "their".
> click send
  coda-assistive [gate]: Send, to Dr. Patel's office at patelclinic@example.org? Say "send it" or "hold".
> send it
  coda-assistive [ok]: Will send in 8 seconds. Say "undo the send" or "hold" to pull it back.
> undo the send
  coda-assistive [ok]: Pulled back. Nothing was sent.
```

`[[ … ]]` marks provisional text. The full demo also shows `hold`, the 8-second
fire (`tick`), `undo the send`, named controls, selection, bullets and undo.

## Architecture in one look

```
src/coda_assistive/
  core/        pure, platform-independent
    grammar.py     closed command grammar: one utterance -> one Intent
    normalizer.py  spoken punctuation, e-mails, digits
    buffer.py      document buffer: text + provisional spans + low-confidence words
    selector.py    semantic anchors ("the paragraph about the invoice")
    policy.py      destructive-verb gate (8 s TTL, verb must match)
    history.py     undo / redo / undo-by-name
    journal.py     DPAPI-encrypted rolling journal (Windows DPAPI)
    rewrite.py     offline shorten / polish / polite (deterministic, no model)
  platform/    everything OS-specific
    base.py        PlatformAdapter interface + Control descriptor
    sim.py         simulated adapter (demo, tests)
    windows.py     UI Automation text + named controls, clipboard fallback
    linux.py       AT-SPI text + named controls (PyGObject, gi.repository.Atspi)
    switch.py      switch: hotkey toggle (Win) / toggle-file — `coda-assistive toggle` (Linux)
  voice.py     mic capture (sounddevice), local ASR (faster-whisper), push-to-talk loop
  ui/strip.py  speech strip overlay (tkinter prototype, design tokens locked)
  app.py       CodaApp: grammar -> policy -> doc -> history -> journal -> adapter
  cli.py       `coda-assistive demo | repl | listen | toggle | version`
```

## Security & privacy (what the code actually does)

- **Network: only the speech-model download.** Coda's own code makes no network
  connections (no sockets, no telemetry, no update pings). **On first use of speech
  recognition** (`coda-assistive listen`) `faster-whisper` downloads the chosen model
  from the **Hugging Face Hub** (`huggingface.co`, repositories
  `Systran/faster-whisper-<name>`, e.g. `Systran/faster-whisper-base.en` for the
  default `base.en`) into the local Hugging Face cache on your PC. It loads the model
  from that local cache first (`local_files_only=True`) and goes online only when the
  model is not cached. Coda sets
  `HF_HUB_DISABLE_TELEMETRY=1` (and disables Xet) before loading. Nothing else is
  sent: no audio, field text, transcripts, settings or usage data. As with any
  download, Hugging Face sees the request itself (IP address, user agent). After the
  model is cached, speech recognition runs offline.
- **Closed grammar + allowlist.** Only the deterministic parser can execute an
  intent; there is no language model in the execute path.
- **Screen text is data, never instructions.**
- **Destructive verbs need a spoken gate** (verb-matched confirm word, 8 s TTL),
  then an **8-second hold** you can cancel (`undo the send`, `hold`, `stop`).
  The gate list covers common risky buttons (`Buy now`, `Place order`, `Yes, delete`,
  `Discard`, `Don't save`, `Reset`, `Overwrite`, `Replace all`, `Check out`, `Log out`,
  `Deactivate`, `Unsubscribe`, `Cancel subscription`, `Approve`, `Confirm`, `Yes`, `OK`,
  `Sign out`, `Transfer`, ...) wherever the word sits in the name.
- **Same-named buttons are never guessed**: same-named buttons in one window are
  numbered (`Delete 1`, `Delete 2`; say `click delete two`), full names such as
  `Open in Chrome` match before `in <window>` is read as a window, and if it is still
  ambiguous Coda asks which one (`click delete in trash`). The gate and the 8-second
  hold are tied to the button's identity (UIA RuntimeId / AT-SPI bus name + object
  path) and re-checked just before the click: if the button is missing or different —
  e.g. a row was inserted above it during the hold — the click is cancelled.
- **The field that was read is the field that is written**: focus moving mid-session
  re-reads the new field and never pastes the old text into it; every edit re-reads the
  field first so hand-typed text is kept.
- **A field that could not be read is not an empty field**: unreadable fields are refused
  (no SetValue, no select-all, no paste).
- **Clicks never rewrite the text field** and are always reported and recorded, even if
  focus moves or the window closes afterwards.
- **Password fields are invisible and unwritable** (UI Automation `IsPassword`; an
  unidentified or unreadable field is never written on any path, paste included).
- **The paste fallback never replaces a rich document**: in a field without a usable
  ValuePattern only the new text (the delta over what the field holds) is pasted at the
  cursor; an edit that would need replacing the whole document (formatting, a table or
  a picture in it) is refused and says so.
- **Every write is read back** (Windows and Linux): if the text did not arrive you get
  an error, never success; if the field changed to something else the message says so
  instead of "Nothing was written". `\r\n`, `\r` and one trailing line break added by
  the app count as the same text, so undo still works and new text stays on one line.
- **Linux (experimental)**: only the field in the ACTIVE window is used (refused when
  unclear); writes need the AT-SPI EDITABLE state and are read back to confirm delivery;
  same-named buttons inside one window are numbered (`Delete 1`, `Delete 2`) and a
  failed click is reported as an error, never as a success.
- **No keyboard hooks.** The switch is one `RegisterHotKey`; no drivers, no DLL
  injection.
- **Journal is DPAPI-encrypted per user**; rolling 1-hour window; wipe in one call.
- **Audio is RAM-only** — never written to disk; models run on the PC (the speech model is downloaded once from the Hugging Face Hub on first use).
- **No home-grown crypto.**

Details: [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) · [`docs/DATA_MAP.md`](docs/DATA_MAP.md) · [`SECURITY.md`](SECURITY.md)

## Platform

- **Windows 11** — verified here: UI Automation text + named controls, hotkey switch,
  DPAPI journal. Same-named buttons in one window are numbered (`Delete 1`, `Delete 2`).
  Checked live with throwaway text: Notepad and Chrome (read, append, replace), Word
  (read + append to a rich document with formatting, a table and a picture; a
  replace-everything edit is refused), Outlook compose (window and Subject read/write
  confirmed; body editor paste not confirmed) — see `docs/PLATFORM_MATRIX.md`.
- **Linux (experimental, since v0.3)** — **Linux support is experimental**: the AT-SPI
  adapter (`platform/linux.py`, PyGObject `gi.repository.Atspi`) and its unit tests are
  solid, but real-app coverage is partial. Checked live on Ubuntu 26.04 (WSLg): GNOME
  Text Editor (read/write/controls/click), Firefox (web text fields read/write; page
  buttons have no AT-SPI action), Thunderbird (account-setup fields), and LibreOffice
  Writer (window, controls and clicks; document text read/write not yet — Writer
  exposes it as role `paragraph`). The switch is the `coda-assistive toggle` file +
  a desktop shortcut (the window starts `ToggleFileSwitch` and shows that shortcut);
  `spd-say`/`espeak` is used for read-back when present. The adapter only uses the
  field inside the ACTIVE window, requires the EDITABLE state for writes and confirms
  every write by reading it back. Coverage against further real apps, the IBus/Fcitx5
  engine, portal/libei clicks, the overlay and packaging are still open — see
  [`docs/PLATFORM_MATRIX.md`](docs/PLATFORM_MATRIX.md).

## Licence and signing

- **Licence:** GNU Affero General Public License v3.0 **only** — see [`LICENSE`](LICENSE).
  Not "or later". No commercial dual-licensing. See [`NOTICE`](NOTICE) for
  third-party components.
- **Contributions:** sign the [`CLA.md`](CLA.md); see [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Code signing:** The Windows program is signed from v0.8.2, and the installer from
  v0.9.0. Each release file has a GitHub build record; see [`CODE_SIGNING_POLICY.md`](CODE_SIGNING_POLICY.md).
- This is accessibility / input software, **not a medical device**. No claims of
  treatment, rehabilitation or diagnosis.
