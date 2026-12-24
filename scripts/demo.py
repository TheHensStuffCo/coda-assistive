# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""Run the scripted demo without installing the package.

    python scripts/demo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from coda_assistive.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["demo"]))
