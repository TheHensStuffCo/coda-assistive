# Changelog

All notable changes are documented here. The format follows Keep a Changelog;
versions follow Semantic Versioning.

## [0.9.0] — 2026-12-31

- **Windows installer** (`packaging/coda-assistive.iss`, Inno Setup): installs for the current user without an administrator, adds a Start menu entry and an optional desktop icon, updates an older installed version in place, and is removed in Windows Settings. The uninstaller asks whether to remove the settings and the downloaded speech model; the default is to keep them. The zip is still available.
- The program tells Windows that it is running, so an update or uninstall asks you to close Coda first.
- The installer and the uninstaller are signed as well as the program. GitHub builds all three; see `CODE_SIGNING_POLICY.md`.

## [0.8.2] — 2026-12-30

- **Windows program signed from v0.8.2**: release builds are signed by the maintainer with a Certum Open Source Code Signing certificate after GitHub builds and records the program; a second GitHub workflow checks the signature and that only the signature was added, packs the zip, makes checksums and build records, and updates the draft. The app itself works the same as in v0.8.1.

## [0.8.1] — 2026-12-23

- Release workflow: each release file gets a public GitHub artifact attestation (a Sigstore build record) from a separate release job; Windows builds remain unsigned. See `CODE_SIGNING_POLICY.md`.
- README corrections: added the maintainer credit line and updated the preview note and "What works today" heading to v0.8. Release notes for v0.8.1 added.

## [0.8.0] — 2026-12-22

### Clipboard wait follows the real field, release prep (round 8)

- **A field change is not treated as proof that the app read the clipboard.** If the
  field changes while Coda is waiting (for example, the user presses a key) and neither
  Coda's words nor the old clipboard text has arrived, Coda keeps its words on the
  clipboard and keeps waiting up to the 5-second limit. The old clipboard is restored
  only after Coda's words arrive or the old clipboard text was clearly pasted.
- **Coda's words arriving together with another change are both kept**, and Coda follows
  the real field text. `scratch that` is offered only for text that came from the
  clipboard — never to remove something the user typed.
- Tests added for a keypress during a 1-second and a 3-second late paste, for inserting
  and replacing, and for keypress-only/wrong-clipboard combinations (387 passing).
- v0.8.0 version, README download names, `docs/release-notes/v0.8.0.md`.

### Clipboard timing, table-safe corrections, cache-first model (round 7)

- **Clipboard timing after Ctrl+V**: Coda keeps its words on the clipboard until the
  field shows them (checking for up to 5 seconds) and only then restores the old
  clipboard — apps like Word read the clipboard late. If the words never appear, the
  old clipboard is not put back (a late paste could still use it); Coda's words stay on
  the clipboard and the reply says so. If wrong text arrives instead, Coda says so
  clearly (`WrongTextArrived`) and offers to remove exactly that text (say
  `scratch that`). Applies to inserting and replacing.
- **Corrections in Word documents with tables**: when UIA character movement selects
  the wrong words (table marks), Coda falls back to UIA's own text search (`FindText`)
  for the matching occurrence; the selection must still read back as exactly the
  expected words at the expected offsets or nothing is changed.
- **After any refusal** the cursor is put back and nothing is selected, so the next
  command works.
- **Whole-field change/undo** is allowed when the whole field is Coda's own words (e.g.
  dictate `hello` in an empty box, then `change hello to goodbye`, then `undo that`);
  text Coda did not put there still cannot be replaced as a whole.
- **Speech model loaded from the local cache first** (`local_files_only=True`); Coda
  goes online to the Hugging Face Hub only when the model is missing. Docs updated.
- **Chrome textarea**: Chrome's TextPattern adds one trailing paragraph mark that is not
  in the value; when ValuePattern matches TextPattern up to that single break, the
  ValuePattern text is used so diffs and the caret agree.
- Tests added for each item (380 passing at this point).
- Live repeats with throwaway text (item 7) — `CLIPBOARD TEST` on the clipboard before
  each run, confirmed absent from every read and still on the clipboard at the end:
  Word (plain and with table/picture), Chrome web editor and Chrome text box all passed
  insert, change, scratch and undo with words, line breaks and formatting compared
  before and after — results in `docs/PLATFORM_MATRIX.md`.

### Rich-field corrections, strict plain edits, honest network notes (round 6)

- **Voice corrections work in rich fields** (Chrome web editors/text boxes, Word, Windows 11
  Notepad): `change X to Y`, `make that`, `scratch that` and `undo that` select only the
  exact words with a UIA TextPattern range, read the selection back (must be exactly the
  expected words in the same focused field), pass the clipboard check, then paste the
  replacement or press Delete for a removal, and read the whole field back to confirm
  everything else is unchanged. Whole-document replacement is still refused; if the
  words appear more than once and Coda cannot tell which is meant it asks and changes
  nothing; Coda's own last insertion is undoable by voice.
- **Full row text is compared** before clicking; shortening happens only in the spoken
  question and in the cancellation message.
- **`QTextEdit` and any unknown edit control are treated as rich**; `SetValue` is allowed
  only on a known plain Windows `Edit` control (`EditControl`, window class `Edit`, not
  in a browser/web view).
- **Linux rich editors are never rewritten whole**: role `text` (e.g. Thunderbird's
  message body) only gets appended new words via `EditableText.insert_text`, otherwise
  the write is refused; only role `entry` may use `set_text_contents`.
- **Network statements corrected** in `README.md`, `SECURITY.md`,
  `CODE_SIGNING_POLICY.md`, `docs/DATA_MAP.md`, `docs/ARCHITECTURE.md` and
  `docs/THREAT_MODEL.md`: the speech model is downloaded on first use from the Hugging
  Face Hub (`Systran/faster-whisper-<name>`) into the local cache, with Hub telemetry
  disabled; nothing else is sent and recognition runs offline afterwards.
- Public docs no longer describe the private incident notes (kept separately), no longer
  claim signed Linux packages (none are published), and `.github/workflows/ci.yml` now
  pins every action to a full commit ID.
- Tests added for each item (364 passing at this point). Insertion at a cursor that is not
  where Coda planned keeps its open span, so `scratch that`, `make that` and undo still
  target the words that actually arrived.
- Live repeats with throwaway text (item 9): Notepad passed insert / change / scratch /
  undo with words, line breaks and formatting compared before and after; Word and the
  Chrome web editor/text box could not be completed because another program on the PC was
  using the clipboard and foreground during the runs — results in `docs/PLATFORM_MATRIX.md`.

### Line breaks, rich fields, selection and undo (round 5)

- **Raw text is kept for writing back; `canonical_text()` is only used for comparing.**
  Dictating into a field holding `Line one\r\nLine two` keeps the `\r\n`; a trailing line
  break stays last (`Hello\r\n` + "world" -> `Hello World\r\n`) and undo restores the
  exact original text (`platform/base.py::split_trailing_break`, `app.py`).
- **Rich fields never use `ValuePattern.SetValue`** (which strips formatting): any
  `DocumentControl`, any `RichEdit*` control (WordPad, Windows 11 Notepad) and edit
  controls inside a browser/web view (Chrome, Edge, Firefox, WebView) are written only
  by pasting the new words at the cursor (Windows). Plain dialog `Edit` controls may
  still use SetValue.
- **Cursor and selection are checked before pasting**: if text is selected the paste is
  refused with a message saying so; if the cursor position/selection cannot be read the
  paste is refused; a mid-field insert lands at the cursor and success is reported only
  when the new words are at the cursor and the rest of the field is unchanged.
- **Writes are refused if focus moved** to another field between reading and writing
  (fresh check right before SetValue / Ctrl+V).
- **Clipboard guard**: Coda checks the clipboard still holds its own words just before
  pasting and leaves the clipboard alone (no paste) if another app changed it; after the
  paste the old clipboard is restored only if nobody copied anything newer.
- **A paste reply tells the user how to undo it** ("press Ctrl+Z"), and a refusal to
  replace a whole document also points to Ctrl+Z.
- **Reused rows**: for same-named buttons the row text is saved with the gate and hold
  ("Delete 2, in row Invoice 14?"); the question warns when the row cannot be read, and
  the click/hold is cancelled if the row text changes under the same button identity
  (Windows: row/list item text; Linux: AT-SPI list/table row).
- **Whole-word name matching**: `send` no longer matches `Resend code`, `delete` does
  not match `Undelete`; spoken numbers above twenty work (`delete twenty one` /
  `twenty-one` -> `Delete 21`, up to ninety-nine).
- **More gated buttons**: `Withdraw`, `Sell`, `Trade`, `Revoke`, `Wipe`, `Power off`,
  `Log off`, `Donate`, `Subscribe`, `Book now`.
- **Public signing documents and release workflow**: `CODE_SIGNING_POLICY.md` rewritten
  to state that Windows builds are unsigned; the SignPath sentence removed from
  `CLA.md`; the platform matrix signing row corrected; unused SignPath steps removed
  from `release.yml`; every action pinned to a full commit ID; releases are created as
  drafts (`gh release create --draft`).
- Tests added for every item (`tests/test_app.py`, `tests/test_platform.py`,
  `tests/test_windows.py`, `tests/test_workflows.py`): 340 passing.
- Real-app repeats with throwaway text (item 10): classic multi-line text box and a
  RichEdit box done; Word and the Chrome web editor repeats were **not completed** in
  this round — see `docs/PLATFORM_MATRIX.md`.

### Windows and Linux safety (round 4)

- **The gate and the 8-second hold are tied to the button's identity** (UI Automation
  RuntimeId on Windows, bus name + object path on Linux), not its position or number;
  the button is re-found by identity and re-checked just before the click. A row
  inserted above the chosen button cancels the click instead of hitting a different row.
- **`find_control` matches the full spoken name first** (`Open in Chrome`,
  `Edit in browser`); only when no button has that full name is `name in <window>` read
  as a window filter. Spoken numbers match numbered buttons (`delete two` -> `Delete 2`).
- **Windows paste fallback never selects all / replaces a rich document**: for
  dictation only the new text (the delta over the field's current text) is pasted at
  the cursor; an edit that would need replacing the whole document (formatting, a
  table, a picture) raises `WriteRefused` and says so.
- **Every Windows write is read back** after SetValue or paste; if the text did not
  arrive the reply is an error, never success.
- **Line-break equivalence** (Windows and Linux): `\r\n`, `\r`, one trailing line break
  added by the app and Word's table cell mark `\x07` count as the same text, so the
  field is not treated as changed (undo still works) and new text does not start a new line.
- **A failed write check after the field changed no longer says "Nothing was written"** —
  the message shows what the field reads now and asks you to check it.
- **More gated buttons**: `Logout`, `Signout`, `Reply all`, `Empty Recycle Bin`,
  `Move to trash`, `Accept`, `Agree`, `Install`, `Shut down`, `Restart`.
- Scripts no longer contain machine-specific user paths (relative to the repository).
- Tested on real Windows apps with throwaway text: Notepad, Word, Chrome and Outlook
  compose — results in `docs/PLATFORM_MATRIX.md`.


### Linux (experimental)

- `write_field` (AT-SPI) now raises `WriteRefused` when `set_text_contents` throws or
  returns `False`, and reads the field back to confirm the text arrived — success is
  never reported otherwise.
- `_focused()` only uses a field inside the **ACTIVE** top-level window; when there is
  no active window or more than one, it refuses (`FieldUnreadable`).
- `field_key()` uses the accessible's bus name (the process id when the GI binding does
  not expose the bus name) and object path, so two unnamed fields in one window differ.
- `_is_editable()` requires the AT-SPI `EDITABLE` state: read-only text boxes are
  refused for writing and skipped by `focus_field`.
- `coda-assistive ui` on Linux starts `ToggleFileSwitch`, and the window shows the
  toggle shortcut (`coda-assistive toggle`) instead of the Windows hotkey.
- A failed click (no action, `do_action` returning `False`, exception, or a control
  that changed) now raises `ActionFailed`, is reported as an error and is **not** saved
  in the undo history.
- Same-named buttons in one window are numbered on Windows and Linux (`Delete 1`,
  `Delete 2`); `click delete` asks which one and `click delete 2` picks it.
- Tested on Ubuntu 26.04 (WSLg) with throwaway text: GNOME Text Editor, Firefox and
  Thunderbird work for text fields; LibreOffice Writer exposes its document text as
  role `paragraph`, so read/write is refused there for now. Results in
  `docs/PLATFORM_MATRIX.md`; Linux is marked **experimental** in the README.

### Added

- **More risky buttons are gated**: `Buy now`, `Place order`, `Yes, delete`, `Discard`,
  `Don't save`, `Empty trash`, `Clear all`, `Reset`, `Format`, `Overwrite`, `Replace all`,
  `Checkout`, `Check out`, `Sign out`, `Log out`, `Deactivate`, `Unsubscribe`,
  `Cancel subscription`, `Approve`, `Confirm`, `Yes`, `OK` and `Transfer`. The risky word
  is found anywhere in the button name; a specific verb beats a generic one
  (`Yes, delete` -> delete).
- **Same-named buttons ask which one.** When more than one control matches the spoken
  name, Coda lists them (name + window) and asks instead of choosing; answer with
  `click <name> in <window>` (`AmbiguousControl`).
- **Confirmation words for every gated verb**: `<verb> it` for single-word verbs
  (`buy it`, `reset it`, `discard it`) and `confirm <verb>` for multi-word verbs
  (`confirm sign out`, `confirm clear all`, `confirm don't save`).
- `PlatformAdapter.read_field()` separates an **empty** field (`""`) from a field that
  **could not be read** (`FieldUnreadable`).

### Changed

- **The field that was read is tracked.** If focus moved to another field, Coda re-reads
  the new field and never writes the old field's text into it (`FieldMoved`, undo history
  for the old field is dropped). Before every write it re-checks the field identity.
- **The field is re-read before every edit.** If the text differs from what Coda last
  wrote (hand-typed changes), the current text is used so hand-typed text is kept.
- **A field that could not be read is refused, never treated as empty**: no dictation,
  correction, undo or write; no SetValue, select-all or paste; the reply says so.
- **Clicks never write to the text field.** Once a click has happened it is always
  reported as clicked and recorded, even if focus moves, the window closes or no text
  field is focused (including held clicks fired by `tick()`). Undoing a click does not
  rewrite the field either.
- **Buttons are checked before they are clicked**: the gate and the 8-second hold record
  the button's name and window; Windows and Linux `invoke_control` verify the element's
  name and top-level window before clicking and cancel with a message if either changed.
- **Password, unidentified and unreadable fields are never written**, on every path
  including the clipboard paste fallback; the paste fallback selects all first (replaces,
  never duplicates) and puts the user's clipboard back (refusing when it holds non-text
  content).

## [0.7.0] — 2026-12-21

### Added

- **Settings**: `config.json` (%APPDATA%\CodaAssistive on Windows,
  ~/.config/coda-assistive on Linux) for the speech model and the Windows switch
  hotkey. Edit it in the window's **Settings...** dialog, or from a terminal:
  `coda-assistive config --model small.en --hotkey ctrl+alt+f9`.
- `coda-assistive config` prints the config path and current values; `ui` and
  `listen` use the configured model and hotkey.

### Changed

- `CodaAssistive.exe` is now built as a windowed app: double-clicking opens only
  the Coda Assistive window (no console window behind it). Started from a terminal
  with arguments (`demo`, `repl`, `listen`, `toggle`, `config`, `version`), it
  attaches to that terminal so the CLI output still appears there.

## [0.6.1] — 2026-12-21

### Fixed

- First-time model download no longer prints Hugging Face warnings: the recognizer
  disables HF telemetry and sets `HF_HUB_DISABLE_SYMLINKS_WARNING` / `HF_HUB_DISABLE_XET`
  before faster-whisper loads the model.

## [0.6.0] — 2026-12-21

### Added

- **Windowed launcher**: `coda-assistive` with no subcommand, `coda-assistive ui`, and
  double-clicking `CodaAssistive.exe` open the Coda Assistive control window (tkinter:
  status line, response line, Start/Stop button; Enter or Ctrl+Alt+Shift+F12 toggles
  the microphone; the console window Windows creates on double-click is hidden).
  Fixes the Windows exe appearing to do nothing when double-clicked (it was a
  console CLI, so the window closed immediately).

## [0.5.0] — 2026-12-21

### Changed

- **Renamed to Coda Assistive** because `coda` is already a product (coda.io):
  repository `coda-voice` -> `coda-assistive`, Python package `coda` ->
  `coda_assistive`, distribution `coda-voice` -> `coda-assistive`, console command
  `coda` -> `coda-assistive`, Windows executable `coda.exe` -> `CodaAssistive.exe`,
  release zip `coda-assistive-<version>-windows-x64.zip`, toggle file
  `coda-assistive.toggle`.
- SignPath Foundation declined the application; the
  signing steps stay gated off (`SIGNPATH_SIGNING_ENABLED=false`) and the
  releases stay unsigned.

## [0.4.0] — 2026-12-20

### Added

- **Windows executable**: `packaging/coda-assistive.spec` builds a one-file `CodaAssistive.exe`
  with PyInstaller (CLI, UI Automation adapter, microphone capture and
  faster-whisper). `CodaAssistive.exe version`, `demo` and the start of `listen --sim`
  verified from the frozen exe.
- Release workflow also builds the exe, zips `coda-<version>-windows-x64.zip`
  (CodaAssistive.exe + LICENSE + README.md), writes `SHA256SUMS.txt`, and on a `v*` tag
  publishes the GitHub Release with all assets. Release notes come from
  `docs/release-notes/<tag>.md`.
- README: Download section (exe, wheel, sdist, checksums).
- Repository: issue and pull-request templates; rulesets on `main` and on
  release tags.

### Fixed

- `ToggleFileSwitch` now watches file mtime **and size**, so two toggles inside
  one coarse mtime tick are both seen (flaked once on a CI runner); the
  toggle-file test got a longer second-event deadline.

## [0.3.0] — 2026-12-20

### Added

- **Linux adapter** (`coda_assistive/platform/linux.py`): AT-SPI via PyGObject
  (`gi.repository.Atspi`) — focused-field text (`Text` / `EditableText`),
  named controls in the active frame (`Action`), `focus_field` via
  `Component.grab_focus`, `speak` via `spd-say`/`espeak` when present.
  Password fields (`password text`) are invisible. Gracefully inert when
  PyGObject/Atspi is unavailable.
- **Linux switch** (`coda_assistive/platform/switch.py`): `ToggleFileSwitch` watches a
  toggle file written by the new `coda-assistive toggle` command — bind a desktop
  shortcut to it. `SwitchController` is shared with Windows.
- `coda-assistive listen` picks `WindowsAdapter` on Windows, `LinuxAdapter` on Linux,
  `SimAdapter` with `--sim`; new `coda-assistive toggle [--path]` command.
- `verb_for_name` moved to `platform/base.py` (shared by both adapters).
- Tests: `test_linux_adapter.py` (fake Atspi backend, 9 tests) and toggle-file
  switch tests — 132 tests pass.

### Verified on Linux

- Ubuntu 26.04 (WSL): the Atspi binding loads on an accessibility bus (a11y
  registry activates), the adapter reports `available=True`. Verified end to
  end against a real GTK4 app (zenity): FOCUSED `text` field detected, text
  read `""`, `write_field("hello from coda")`, read back `"hello from coda"`,
  `list_controls()` -> `['Cancel', 'OK']`, and `Action.do_action` (`click`) on
  `OK` closed the dialog (zenity exited rc 0). The fake-backend tests pass
  inside that distro too.
- Qt5 (PyQt5 window with QLineEdit + buttons, `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`):
  app on the bus, `Component.grab_focus` -> FOCUSED `text 'Subject'`,
  `write_field('hello qt')` -> read back `hello qt`, `list_controls()` ->
  `['Send', 'Save draft']`. On WSLg the X11 `AT_SPI_BUS` root atom had to be
  set for Qt to find the a11y bus (WSLg quirk; normal desktops set it).
- GNOME Text Editor (GTK4/libadwaita): the document `text` view sits at depth
  23 -> `_focused()`/`_walk()` depth limits raised to 30, budget 2000 (was
  12-14 / 500-600). Exposure was flaky under WSLg (frame skeleton on most
  launches).
- GNOME 50 nested session (devkit) inside WSLg (`gnome-shell --devkit --no-x11`,
  after installing `mutter-dev-bin` and starting the user PipeWire services):
  a Wayland-native GTK4 app (`zenity`, `WAYLAND_DISPLAY=wayland-1`) gave
  focused `text 'Type here'`, write/read `hello from coda gnome`, controls
  `['Cancel', 'OK']`. Fix found: GNOME Shell's own a11y tree reports its
  'Main stage' as FOCUSED — `_focused()` now skips `gnome-shell` /
  `mutter-devkit` apps.
- Portal with the GNOME backend exposes 29 interfaces, including
  RemoteDesktop, ScreenCast, GlobalShortcuts, InputCapture, Clipboard
  (systemd unit needs `graphical-session.target`, so it was started manually).
  The GlobalShortcuts provider service failed to start in this setup; portal
  permission dialogs land on the devkit's virtual monitor and cannot be clicked.
- Manual probe script `scripts/probe_focus.py` (zenity focus/read/write/controls/
  click). Gotcha found with it: a GTK4 app only joins the AT-SPI bus when the
  desktop portal answers GTK's `org.freedesktop.portal.Settings.ReadAll`; after
  the GNOME shell died the stale portal hung, GTK4 apps left the bus and the
  probe saw no focused field. Restarting xdg-desktop-portal-gnome +
  xdg-desktop-portal restored it.
- Not yet verified: LibreOffice/Firefox/Thunderbird, Wayland-native quirks
  beyond WSLg, Fedora or Mint.

## [0.2.0] — 2026-12-20

### Added

- **Voice pipeline** (`coda_assistive/voice.py`): `SoundDeviceMic` (sounddevice), local
  `FasterWhisperTranscriber` (faster-whisper, word confidence -> uncertain
  words, stop-words filtered), `MockTranscriber`, `VoiceLoop` push-to-talk
  controller (press/release → transcribe → `CodaApp.handle`), and
  `read_wav_mono16k` (stdlib WAV decoder).
- **Switch** (`coda_assistive/platform/switch.py`): `HotkeySwitch` — one `RegisterHotKey`
  toggle (Ctrl+Alt+Shift+F12 by default), background message loop, no hooks —
  and the pure-logic `SwitchController`.
- **Speech strip prototype** (`coda_assistive/ui/strip.py`): 64 px, no-activate, always-on-top
  tkinter overlay with the locked design tokens; thread-safe `post()`.
- **Offline rewrite ops** (`coda_assistive/core/rewrite.py`): `shorten`, `polish`, `polite`
  wired into `fix.transform` (deterministic, no model, undoable).
- **8-second send hold**: a confirmed destructive action is queued
  (`PendingHold`) and fired by `CodaApp.tick()`; `undo the send`, `hold`,
  `stop` or `undo that` pulls it back before it fires.
- `coda-assistive listen [--model …] [--sim]` command.
- New tests: `test_voice.py`, `test_switch.py`, `test_strip.py`,
  `test_rewrite.py`, delayed-send tests (122 tests total).

### Changed

- `pyproject.toml`: version 0.2.0; optional extras `voice`
  (`sounddevice`, `faster-whisper`) and `win` (`uiautomation`).
- Verified end-to-end on Windows: Windows SAPI WAV → `FasterWhisperTranscriber`
  (tiny.en) → `CodaApp.handle` → punctuated document text.

## [0.1.0] — 2026-12-20

### Added

- `coda_assistive.core.grammar` — closed command grammar: one utterance, one Intent
  (type / fix / act / undo / control); deterministic, no model.
- `coda_assistive.core.normalizer` — spoken punctuation, capitalisation, spoken e-mail
  addresses, long spoken digit runs.
- `coda_assistive.core.buffer` — document buffer with provisional ("open") spans and
  low-confidence word ranges.
- `coda_assistive.core.selector` — semantic anchors: `the word Kestrel`,
  `the paragraph about the invoice`, `the sentence above …`, ordinals.
- `coda_assistive.core.policy` — destructive-verb gate: 8 s TTL, verb-matched confirm
  word, any other speech cancels.
- `coda_assistive.core.history` — undo, redo, undo-by-name (`undo the send`).
- `coda_assistive.core.journal` — rolling 1-hour journal, DPAPI-encrypted on Windows.
- `coda_assistive.app.CodaApp` — wires grammar → policy → doc → history → journal → adapter.
- `coda_assistive.platform.sim` — simulated adapter (demo, tests).
- `coda_assistive.platform.windows` — UI Automation text + named controls (focused
  window), clipboard/SendInput fallback, password fields invisible.
- `coda_assistive.cli` — `coda-assistive demo`, `coda-assistive repl [--live]`, `coda-assistive version`.
- 109 tests; CI (Windows + Linux, Python 3.12/3.13); AGPL-3.0-only licence;
  NOTICE, CODE_SIGNING_POLICY, SECURITY, CONTRIBUTING, CLA, docs.
