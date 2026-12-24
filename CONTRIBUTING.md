# Contributing to Coda Assistive

Thanks for helping. Three rules:

1. **Licence:** every source file starts with
   `# SPDX-License-Identifier: AGPL-3.0-only` and a copyright line.
   No proprietary code, no GPL-incompatible code. New dependencies must be
   OSI-approved and compatible with AGPL-3.0-only; update `NOTICE`.
2. **CLA:** sign `CLA.md` before we can merge (one short form; we need it to
   keep the project licensable).
3. **Tests:** `python -m pytest -q` must pass on Windows and Linux.

## Development

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pip install uiautomation   # optional, Windows live adapter
$env:PYTHONPATH = "src"
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts\demo.py
```

## Ground rules for new commands

- Command phrases are matched **as the whole utterance** and only at the head.
  Never let a dictation word trigger an action.
- Destructive verbs go through `coda_assistive.core.policy.Policy`; never call the
  adapter directly.
- Every mutation of the document goes through `History.record` with a
  before-snapshot so that `undo that` always works.
- Uncertainty is shown, never guessed.
- Keep console messages ASCII.

## Commit style

Short imperative subject line, why in the body. Reference the issue.
