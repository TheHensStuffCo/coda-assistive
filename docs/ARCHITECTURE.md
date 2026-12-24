# Architecture

## One utterance, one loop

```
microphone / text  ──►  grammar.parse  ──►  Intent  ──►  Policy (gate?)  ──►  CodaApp  ──►  PlatformAdapter
                                               │                                │
                                               ▼                                ▼
                                       normalizer (dictation)          Doc (text + open spans) · History · Journal
```

Everything that runs is deterministic Python (3.12+) with the standard library
only. Coda's own code makes no network connections and there is no model in the execute
path. The one network access is the speech model: on first use of speech recognition
`faster-whisper` loads it from the local cache first (`local_files_only=True`) and only
downloads it from the Hugging Face Hub when it is not cached (see `docs/DATA_MAP.md`).

## Modules

| Module | Responsibility |
|---|---|
| `core/grammar.py` | Closed grammar. `parse(utterance) -> Intent(kind, action, args, raw)`. Kinds: `type`, `fix`, `act`, `undo`, `control`, `unknown`. Command phrases match only as the whole utterance. |
| `core/normalizer.py` | Spoken punctuation / capitalisation / spoken e-mail / digit runs for dictation. Pure functions. |
| `core/buffer.py` | `Doc`: text + `Span`s (provisional = `open`) + `uncertain` ranges. All offsets maintained on insert / replace / delete. |
| `core/selector.py` | Semantic anchors -> `Hit(kind, start, end, text)`: `the word X`, `the words X`, `the sentence about X`, `the sentence above X`, `the paragraph about X`, `the first/last sentence`. |
| `core/policy.py` | Destructive-verb gate: `open()`, `gate()` (TTL 8 s), `resolve('confirm'|'hold'|'other')`, `is_destructive()`. |
| `core/history.py` | `Action(seq, ts, verb, description, before, after, payload)`; `record`, `undo_last`, `undo_named`, `redo_last`. |
| `core/journal.py` | Rolling journal with a `Protector`: `WindowsDPAPI` (crypt32, no home-grown crypto) or `NullProtector` for dev/tests only. |
| `app.py` | `CodaApp.handle(utterance, uncertain=None) -> Response`. Routes intents, enforces gate flow, performs document edits, records history, syncs the adapter. |
| `platform/base.py` | `PlatformAdapter` ABC + `Control` descriptor. |
| `platform/sim.py` | Simulated field + controls (`Send`, `Save draft`, `Attach files`, `Discard`). |
| `platform/windows.py` | Windows: UI Automation focused-control text, named controls by tree walk, clipboard + Ctrl+V fallback, SAPI speak. |
| `cli.py` | `coda-assistive demo`, `coda-assistive repl [--live]`, `coda-assistive version`. |

## Platform adapter contract

```python
class PlatformAdapter(ABC):
    read_field_text() -> str
    write_field(text) -> None
    list_controls() -> list[Control]
    invoke_control(ctrl) -> str
    undo_control(ctrl) -> str
    focus_field(name) -> bool
    speak(text) -> None
```

`Control(id, name, kind, verb, detail, done)` — `verb` is what the policy gate
inspects (`send`, `delete`, ...). A new platform = one new file in `platform/`.

## Gate flow (the rule that protects irreversible actions)

1. `click send` -> destructive verb -> `Policy.open(...)` -> Response `kind="gate"`.
2. `send it` / `confirm send` / `confirm` / `go ahead` / `do it` -> confirmed,
   **only if** the word names the gated verb (`send it` for a send gate).
3. `hold` / `cancel` / `stop` -> held.
4. Any other utterance -> gate cancelled, and that utterance is still processed
   normally (dictation keeps working).
5. 8 seconds pass -> gate expires.

## Testing

`tests/` covers normalizer, grammar, buffer, selector, policy, history, journal
(including DPAPI round-trip on Windows), the adapter helpers, the Windows adapter
construction/clipboard, and the full golden path. CI matrix: Windows + Ubuntu,
Python 3.12 / 3.13.
