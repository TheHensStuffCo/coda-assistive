# SPDX-License-Identifier: AGPL-3.0-only
"""The scripts folder must not contain one machine's absolute user paths."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
PERSONAL_USER_PATH = re.compile(r"users[\\/](?!public(?:[\\/]|\b))[^\\/\s\"']+", re.IGNORECASE)


def test_no_hardcoded_user_paths_in_scripts():
    hits = []
    for p in (ROOT / "scripts").rglob("*"):
        if p.is_file():
            text = p.read_text(encoding="utf-8", errors="ignore")
            for match in PERSONAL_USER_PATH.finditer(text):
                hits.append(f"{p.name}: {match.group(0)}")
    assert hits == []
