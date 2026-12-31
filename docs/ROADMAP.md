# Roadmap

## v0.1 — done
Core engine + Windows UI Automation adapter + CLI demo/REPL + tests + docs.

## v0.2 — done (2026-12-20)
- Microphone capture (`sounddevice`) + local ASR (`faster-whisper`), word
  confidence -> `Doc.uncertain`, `VoiceLoop` push-to-talk.
- Switch: one `RegisterHotKey` toggle (no hooks) + `SwitchController`.
- 8-second send hold (`PendingHold` + `CodaApp.tick()`), cancelled by
  `undo the send` / `hold` / `stop` / `undo that`.
- Offline rewrite ops `shorten` / `polish` / `polite`.
- Speech strip overlay prototype (`ui/strip.py`, tkinter, locked tokens).
- `coda-assistive listen [--model …] [--sim]`.
- End-to-end verified: Windows SAPI WAV → faster-whisper tiny.en →
  `CodaApp.handle` → punctuated text. 122 tests.

## v0.3 — first pass landed (2026-12-20)
- Done: `platform/linux.py` (AT-SPI text + named controls via PyGObject),
  `ToggleFileSwitch` + `coda-assistive toggle` (desktop-shortcut switch),
  `coda-assistive listen` selects the Linux adapter, fake-Atspi tests (132 total).
- Verified in Ubuntu 26.04 WSL against a real GTK4 app (zenity): focus
detection, text read, write (`hello from coda`), control listing and clicking
`OK` via `Action.do_action` (dialog closed, rc 0). Also Qt5 (PyQt5: focus,
write/read `hello qt`, controls `Send`/`Save draft`). GNOME Text Editor exposes
its text view at depth 23 -> walk depth raised to 30 / 2000 nodes.
- GNOME 50 nested devkit session in WSLg: Wayland-native zenity -> focus,
write/read `hello from coda gnome`, controls `['Cancel','OK']`; fixed
`_focused()` to skip GNOME Shell's own 'Main stage' chrome. Portal with GNOME
backend exposes RemoteDesktop / ScreenCast / GlobalShortcuts / InputCapture /
Clipboard (29 ifaces). Dialogs on the devkit virtual monitor can't be clicked;
GlobalShortcuts provider failed to start in this setup.
- Still open (needs a real Linux desktop with a GUI session): app coverage
  (LibreOffice, Firefox, Thunderbird, Chrome), IBus/Fcitx5 engine for Unicode
  insertion, RemoteDesktop portal/libei clicks, layer-shell overlay / GNOME
  extension, `.deb` via an APT repo, `.rpm` via COPR/OBS, AUR builds (none of these
  Linux packages are built or published yet).
- Tier-1 targets: Ubuntu 24.04/26.04, Mint 22/27, Fedora 45, Debian 13.

## After v0.3
- ~~PyInstaller packaging~~ done in v0.4.0 (`packaging/coda-assistive.spec`, one-file
  `CodaAssistive.exe` attached to the release); installer done in v0.9.0
  (`packaging/coda-assistive.iss`); MSIX still open.
  The Windows program is signed from v0.8.2, and the installer from v0.9.0.
- Wire the strip + earcons into `coda-assistive listen`; read-back with barge-in.
- Streaming partials (sherpa-onnx) for sub-700 ms perceived latency.
- Chinese/other languages; per-user voice adaptation ("Train my voice").
- Optional speaker check (opt-in, off by default, local only).
- VPAT/ACR, third-party pen test, accessibility conformance statement.
