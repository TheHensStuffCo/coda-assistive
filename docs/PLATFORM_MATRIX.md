# Platform matrix

## Windows 11 — v0.1 (implemented)

| Capability | Implementation | Status |
|---|---|---|
| Focused text field read/write | UI Automation (`ValuePattern`, `TextPattern`); `read_field` separates empty (`""`) from unreadable (`FieldUnreadable`); raw text with its line endings is kept for writing back; `write_field` via `ValuePattern.SetValue` only on a known plain Windows `Edit` control (`EditControl`, window class exactly `Edit`, not in a browser/web view). Everything else — `DocumentControl`, `RichEdit*`, browser/web-view edits, `QTextEdit`, unknown edit controls — is treated as rich: never SetValue. Rich fields: new words are pasted at the cursor (selection/cursor checked, rest unchanged, clipboard re-checked, focus re-checked); corrections (`change X to Y`, `make that`, `scratch that`, `undo that`) select only the exact range with a UIA TextPattern range, read the selection back (must be exactly the expected words, same focused field, clipboard check passes), paste the replacement or press Delete, then read the whole field back to confirm everything else is unchanged; a whole-document replacement is refused. Refused for unreadable/unidentified/password fields | done (requires `uiautomation`, optional extra) |
| Named controls | UIA tree walk of the focused control's top-level window (depth 7, budget 400); same-named buttons in one window numbered (`Delete 1`, `Delete 2`), each with a UIA RuntimeId identity and the **full** text of its list/table row (the spoken question shortens it only for display); clicks and holds re-find by identity and re-check name + window + full row text | done |
| Password fields | `IsPassword` -> unreadable (`FieldUnreadable`, never `""`), refused write on every path including paste | done |
| Destructive verb detection | control name -> verb on whole words only (`Send` not `Resend code`, `Delete` not `Undelete`; `Send`, `Delete`, `Buy now`, `Place order`, `Yes, delete`, `Discard`, `Don't save`, `Reset`, `Log out`, `Logout`, `Signout`, `Reply all`, `Empty Recycle Bin`, `Move to trash`, `Accept`, `Agree`, `Install`, `Shut down`, `Restart`, `Withdraw`, `Sell`, `Trade`, `Revoke`, `Wipe`, `Power off`, `Log off`, `Donate`, `Subscribe`, `Book now`, `Cancel subscription`, `OK`, ...) -> `Policy` gate; gate and 8 s hold tied to button identity and row text ("Delete 2, in row Invoice 14?"); same-named buttons numbered / ask which one; spoken numbers up to ninety-nine | done |
| Secret storage | Windows DPAPI (`core/journal.py`) | done |
| TTS | SAPI via `comtypes` (asynchronous, optional) | done |
| Switch (push-to-talk) | Raw Input, device path + button (no global hook) | next (v0.2) |
| Speech recognition | sherpa-onnx streaming + Whisper-class final pass, local | next (v0.2) |
| Strip overlay | 64 px no-activate tool window | next (v0.2) |
| Windows installer | Inno Setup 6, per user, no administrator; Start menu and optional desktop icon; asks the person to close Coda before an update or uninstall | done (v0.9.0) |
| Signing | The Windows program (`CodaAssistive.exe`) is signed from v0.8.2 and the installer from v0.9.0 with a Certum Open Source Code Signing certificate; the zip, wheel and source archive have no Windows signature but each release file has a GitHub build record (GitHub artifact attestation, signed through GitHub and Sigstore). v0.8.1 and earlier are unsigned — see `CODE_SIGNING_POLICY.md`; verify with `SHA256SUMS.txt`, `gh attestation verify` and Windows Properties → Digital Signatures | Windows program signed from v0.8.2 and installer from v0.9.0; v0.8.1 and earlier are unsigned; build record on release files |

### Real-app results (Windows 11, Dec 2026)

Environment: this Windows 11 PC, classic Outlook 16 with a configured account,
`uiautomation`; only throwaway files under `%TEMP%\coda-win-check` were used
(`scripts/win_make_throwaway.py`, harness `scripts/windows_live_check.py`). Apps were
killed or closed without saving after each check; nothing was sent.

| App | Version | Window / focus | Read | Append via dictation | Replace-middle edit | Controls / click | Verdict |
|---|---|---|---|---|---|---|---|
| Notepad | Windows 11 Notepad | `DocumentControl` "Text editor" (`field_key` = UIA RuntimeId) | `Coda throwaway test line 12345.` (with trailing `\r`) | ok, read-back confirmed (`…12345. Coda added this.`) | ok, read-back confirmed (`67890`) | tabs/buttons listed (same-name items numbered), File menu clicked | **works** |
| Word | Word 16.0.20625 (Compatibility Mode), rich `.docx`: bold heading, 3x2 table, inline picture | `DocumentControl` `_WwG` (document itself) | full text incl. table cell marks `\x07`; picture/table structure in the read text | ok: only ` Coda added this.` pasted at the end; read-back confirmed; table marks/formatting preserved | **refused by design** (`WriteRefused`: would need replacing the whole document — formatting, tables or pictures) | ribbon buttons listed; File tab clicked | **read + append work; replace refused** |
| Chrome | Chrome 159.0.8154.113, isolated profile, local throwaway page (textarea + buttons) | `EditControl` "Throwaway field" | `Coda throwaway test line 12345.` | ok, read-back confirmed | ok, read-back confirmed (ValuePattern) | browser chrome buttons listed; File menu clicked | **works** |
| Outlook compose | classic Outlook 16.0.20625, new message from the configured account | window "Untitled - Message (HTML)", body `DocumentControl` "Untitled Message", `EditControl` "Subject" | subject `""`; body read the account's signature text | Subject: ok, read-back confirmed (`Coda throwaway subject 12345.`). Body: **not confirmed** — paste did not land; reported `WriteRefused` ("The text did not arrive") | not attempted | controls listed incl. `Send` (gated verb `send`), `Close`, `Format Text`; nothing clicked; window closed without saving | **Subject works; body editor write not working yet** |

Notes: `Send` is listed with verb `send`, `Format Text` with `format`, `Close 1/2`
with `close` — all gated. During the Word checks a clipboard change from another
program briefly landed in the throwaway document (the paste fallback shares the
clipboard); the safety check reported the mismatch as an error instead of success.

### Round-5 repeats with throwaway text (Dec 2026)

Harness: `scripts/windows_round5_check.py` with `scripts/win_textbox_app.py` (classic
Win32 multi-line `Edit` and a `RICHEDIT50W` box with one bold line; both throwaway
windows created by the check process). Items repeated: 1 line breaks/undo, 2 rich
formatting, 3 cursor/selection/Ctrl+Z.

| App | What was checked | Result |
|---|---|---|
| Classic multi-line text box (`Edit`, plain) | read raw `Line one\r\nLine two\r\n`; dictate "world"; undo | raw text kept with `\r\n` and trailing break (app doc == field raw); `Line one\r\nLine two World\r\n` via SetValue (plain field); undo restored `Line one\r\nLine two\r\n` byte for byte |
| Rich text box (`RICHEDIT50W`, one bold line) | read; dictate "extra words" at the caret; formatting check (`EM_GETCHARFORMAT`) before/after; Ctrl+Z in the app; selected-range refusal | rich field detected (`DocumentControl`, class `RICHEDIT50W`); SetValue never used, paste used; text `Line one\rBold line\rLine three\r` + `Extra words` at the caret (offset 30), rest unchanged, line count kept; bold line still bold, plain line still plain; Ctrl+Z in the app restored the exact text and the bold stayed bold; with a real selection (`Bold line`) the write was refused with *some text is selected* and the field was unchanged |
| Word | repeat with throwaway rich docx | **not completed**: the desktop was in active use; after focus was stolen mid-run a further attempt was stopped. Round-4 results (read, append, replace refused, formatting kept) stand. |
| Chrome web editor | repeat with throwaway contenteditable page (`throwaway-web.html`) | **not completed** in this round for the same reason; the throwaway page and `scripts/windows_round5_check.py web` are ready to run. Round-4 textarea results stand. |

### Round-6 live checks with throwaway text (Dec 2026)

Harness: `scripts/windows_round6_check.py` (insert, `change second to third`, `scratch that`,
`undo that`; words, line breaks and formatting compared before and after). Only throwaway
files under `%TEMP%\coda-win-check` were used.

| App | Result |
|---|---|
| Windows 11 Notepad (`RichEditD2DPT` document, two-line throwaway file) | **passed**: baseline `Coda throwaway line one.\rCoda throwaway line two.\r`; insert `first` added only ` First` at the cursor (line breaks kept, rest unchanged); `scratch that` removed only that text by Delete and matched the baseline exactly; insert `second`; `change second to third` selected exactly `Second` and pasted `Third` with rest and line breaks unchanged; `undo that` restored ` Second`, and a second `undo that` removed Coda's insertion and matched the baseline exactly |
| Word, Chrome web editor, Chrome text box | **not completed**: another program on the PC was using the clipboard and taking the foreground during the runs (other clipboard text was pasted into the throwaway Word document twice; the adapter's read-back check refused to report success and returned an error, and the run stopped). No user document was touched. The harness and throwaway files are ready for a quiet desktop. |

### Round-7 live checks with throwaway text (Dec 2026)

Harness: `scripts/windows_round6_check.py` (insert, `change second to third`, `scratch that`,
`undo that`; words, line breaks and formatting compared before and after). `CLIPBOARD
TEST` was put on the clipboard before each run; checked absent from every read and
still on the clipboard at the end. Throwaway files under `%TEMP%\coda-win-check` only.

| App | Result |
|---|---|
| Word — plain throwaway `.docx` (no table, bold heading) | **passed**: baseline formatting kept (bold heading, no tables/pictures); insert `first` appended only ` First` at the cursor, line breaks kept (3 `\r`), formatting unchanged; `scratch that` removed only that text and matched baseline; insert `second`; `change second to third` replaced exactly `Second`→`Third`, rest and line breaks unchanged; `undo that` restored ` Second`; second `undo that` removed Coda's insertion and matched baseline; `CLIPBOARD TEST` never appeared; clipboard still `CLIPBOARD TEST` at the end |
| Word — rich throwaway `.docx` (bold heading, 3x2 table, inline picture) | **passed**: table text (`\x07` marks) kept; insert and scratch clean; `change second to third` selected exactly `Second`→`Third` (UIA text-search fallback for table marks); undo restored ` Second`; undo of the insertion matched baseline exactly; bold run, table (3 rows), picture and line breaks unchanged throughout; `CLIPBOARD TEST` never appeared; clipboard still `CLIPBOARD TEST` at the end |
| Chrome web editor (contenteditable page, bold word) | **passed**: baseline `Line one\nBold word plain tail` (`bold=1`, `divs=2`); insert/scratch/change/undo all exact; formatting and line break unchanged before/after every step; `CLIPBOARD TEST` never appeared; clipboard still `CLIPBOARD TEST` |
| Chrome text box (textarea, two lines with trailing newline) | **passed**: baseline read via ValuePattern (`Coda throwaway line one.\nCoda throwaway line two.\n`, because Chrome's TextPattern adds an extra trailing paragraph mark); insert at cursor kept line breaks; scratch matched baseline exactly; change replaced `Second`→`Third`; undo restored; formatting/line breaks unchanged; `CLIPBOARD TEST` never appeared; clipboard still `CLIPBOARD TEST` |

## Linux — experimental (first pass)

Linux support is **experimental**: the AT-SPI adapter and its unit tests are solid,
but real-app coverage is partial (see the table below) and interfaces may change.

### Real-app results (Ubuntu 26.04.1 LTS, WSLg, Dec 2026)

Environment: Ubuntu 26.04.1 WSL with WSLg (Weston Wayland `wayland-0`, Xwayland `:0`),
systemd running, `org.a11y.Status` IsEnabled/ScreenReaderEnabled true,
`xdg-desktop-portal-gtk` + `xdg-desktop-portal` started manually (GTK4 apps need
`org.freedesktop.portal.Settings.ReadAll` to answer), snaps on `/snap/bin`.
Only throwaway text was used (a temp `.txt`, `.odt` and home-directory HTML page);
scripts: `scripts/linux_live_check.py`, `scripts/linux_two_apps_check.py`.

| App | Version | Window ACTIVE | Focused field | Read | Write + read-back | Controls | Click | Verdict |
|---|---|---|---|---|---|---|---|---|
| GNOME Text Editor | 50.1 (GTK4/libadwaita, apt) | yes | role `text` | `Coda throwaway test line 12345.` | yes (`Coda wrote this throwaway line 67890.` confirmed) | listed; same-name items numbered (`Open 1` / `Open 2`) | `Close` clicked | **works** |
| Firefox | 162.0.2 (snap; local page with autofocus textarea, `GNOME_ACCESSIBILITY=1`) | yes | role `entry` `Throwaway field` | yes | yes (confirmed) | browser chrome listed (tabs, Back/Reload/...; same-name items numbered) | page `<button>`: no AT-SPI action -> reported as a failed click (error, not history); chrome buttons listed | **works for web text fields; page buttons cannot be clicked via AT-SPI** |
| Thunderbird | 140 ESR (snap; fresh profile, no account) | yes | role `entry` `Full name*` (account setup form) | `""` (empty field) | yes (confirmed) | listed (`Minimize`, `Continue 1/2`, ...) | not attempted | **works on the setup form; compose window not tested (needs a configured account)** |
| LibreOffice Writer | 26.2 (apt, gtk3 VCL plug, `.odt`) | yes (after start-up wait) | role `paragraph`, name `""` | refused (`FieldUnreadable`: not an `entry`/`text`) | refused | menu/toolbar items listed | `Edit` menu item clicked | **text read/write does not work yet** — Writer exposes the document text as role `paragraph`, which the adapter does not accept |

Also verified live: with GNOME Text Editor and Firefox both open, `_focused()` only
follows the **ACTIVE** window (after Firefox becomes active the focused node is its
`Throwaway field` and `field_key()` changes to Firefox's accessible path; the
inactive editor is ignored). When no window reports ACTIVE (LibreOffice before it
finishes starting) the adapter refuses (`FieldUnreadable`) instead of guessing.

Note: the whole-text write shown in the table was the round-4 behaviour. Role `text` is
now handled as a rich editor: only appended new words are inserted (`insert_text`),
otherwise the write is refused.

WSLg caveats: a snap cannot read `/tmp` (private tmp) — point Firefox/Thunderbird at
files in the home directory; a GTK4 app only joins the AT-SPI bus when the portal
Settings call returns (restart `xdg-desktop-portal-gtk`, then `xdg-desktop-portal`,
if a GTK4 window is missing from the bus).

### Linux adapter behaviour

Implementation: `src/coda_assistive/platform/linux.py` (PyGObject `gi.repository.Atspi`);
switch: `platform/switch.py::ToggleFileSwitch` driven by `coda-assistive toggle`
(`coda-assistive ui`/`listen` start it and the window shows the toggle shortcut);
TTS: `spd-say` / `espeak` if present. Unit tests use a fake Atspi backend
(`tests/test_linux_adapter.py`).

- Only the field inside the **ACTIVE** top-level window is used; no active window or
  more than one active window -> refused.
- `field_key()` uses the accessible's bus name (process id when the GI binding does
  not expose the bus name) and object path (`path`, e.g.
  `/org/gnome/TextEditor/a11y/...`), so two unnamed fields in one window differ.
- Writes need the `EDITABLE` state (read-only text boxes refused), must not return
  `False`/raise, and are read back to confirm the text arrived (`WriteRefused`
  otherwise).
- Only role `entry` is treated as a plain text box and may use
  `EditableText.set_text_contents`. Editors with role `text` (multi-line / rich editors,
  e.g. Thunderbird's message body) are treated as rich: the whole text is never
  replaced — only new words added at the end are inserted (`EditableText.insert_text`),
  otherwise the write is refused (`WriteRefused`).
- Same-named controls inside one window are numbered (`Delete 1`, `Delete 2`);
  a failed click raises `ActionFailed` and is reported as an error without history.
- Same-named controls also carry the full text of the list/table row they sit in (AT-SPI
  `list item` / `table row` / `row` / `tree item`), so the gate question names the row
  (shortened only in the spoken question) and a changed row cancels the click.
- Earlier verifications: zenity GTK4 dialog (read, write `hello from coda`, controls
  `Cancel`/`OK`, click closes), Qt5 window (grab_focus, read/write, controls), GNOME 50
  nested devkit session (Wayland-native GTK4; `_focused()` skips GNOME Shell's own
  'Main stage' chrome; portal exposes RemoteDesktop/ScreenCast/GlobalShortcuts/
  InputCapture/Clipboard; portal dialogs on the virtual monitor cannot be clicked and
  the GlobalShortcuts provider failed to start there). `scripts/probe_focus.py` reruns
  the zenity check by hand.

Still open: LibreOffice Writer paragraph text, Thunderbird compose window,
IBus/Fcitx5, portal/libei clicks, packaging.

| Capability | Mechanism | Caveats (Dec 2026) |
|---|---|---|
| Read/edit focused text | AT-SPI text + `EditableText` (atspi/zbus) | coverage is app-dependent; Wayland global coordinates unreliable |
| Insert Unicode text | IBus/Fcitx5 engine helper (primary), AT-SPI `EditableText`, clipboard paste | synthetic keys follow layout, not Unicode |
| Named controls | AT-SPI accessible actions | Firefox, LibreOffice, GTK apps, Chromium/Electron (sometimes need a11y flags) |
| Clicks / keys | RemoteDesktop portal v2 -> libei (GNOME 45+, Plasma 6.1+); XTest on X11 | portal consent needed |
| Switch | DE custom shortcut to `coda-assistive talk` (tap-toggle + silence auto-close); GlobalShortcuts portal on GNOME 48+, KDE, Hyprland-partial | no portal on wlroots/COSMIC/Cinnamon/Xfce |
| Overlay strip | layer-shell on KWin (>= 5.20) and wlroots | GNOME/Mutter lacks layer-shell -> Shell extension or plain window |
| Secret storage | libsecret (Secret Service: GNOME oo7, KWallet ksecretd, COSMIC) + libsodium AEAD | |
| TTS | speech-dispatcher (LGPL-2.1) via D-Bus | piper (GPL-3.0+) only as a subprocess |

### Distro tiers

- **Tier 1:** Ubuntu 24.04 LTS / 26.04 LTS (GNOME), Linux Mint 22.x / 27 (Cinnamon), Fedora 45 Workstation (GNOME), Debian 13 (GNOME). x86_64.
- **Tier 2:** Fedora KDE (Plasma 6.x), openSUSE Leap 16.1 / TW, Pop!_OS 26.04 (COSMIC), Arch (AUR).
- **Not yet:** wlroots (Sway), Hyprland, NixOS, ARM64.

### Packaging

- `.deb` via an APT repo (planned; no Linux packages are built or published yet)
- `.rpm` via Fedora COPR and openSUSE OBS
- Arch AUR PKGBUILD
- AppImage secondary
- Flatpak: **not for full Coda Assistive** (sandbox cannot be an AT-SPI client; no IM engine inside) — at most a clipboard-dictation lite, deferred.

### Tier-1 Linux apps

LibreOffice Writer, Thunderbird, Firefox, Chrome/Chromium, GNOME Text Editor
(Kate on Plasma).
