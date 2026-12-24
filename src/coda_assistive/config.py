# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Coda Assistive contributors
"""User settings for Coda Assistive: one small JSON file.

Windows: %APPDATA%\\CodaAssistive\\config.json
Linux:   $XDG_CONFIG_HOME/coda-assistive/config.json (or ~/.config/...)

Keys:
  model   faster-whisper model name (default "base.en")
  hotkey  Windows switch hotkey, e.g. "ctrl+alt+shift+f12" (default)
"""
from __future__ import annotations

import json
import os
import sys

DEFAULTS = {"model": "base.en", "hotkey": "ctrl+alt+shift+f12"}
MODELS = ["tiny.en", "base.en", "small.en", "medium.en"]

_MODS = {"ctrl": 0x0002, "alt": 0x0001, "shift": 0x0004, "win": 0x0008}


def config_path() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "CodaAssistive", "config.json")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "coda-assistive", "config.json")


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(config_path(), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for k in DEFAULTS:
                v = data.get(k)
                if isinstance(v, str) and v.strip():
                    cfg[k] = v.strip()
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: dict) -> str:
    out = dict(DEFAULTS)
    out.update({k: str(cfg[k]).strip() for k in DEFAULTS if k in cfg and str(cfg[k]).strip()})
    path = config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
        f.write("\n")
    return path


def parse_hotkey(text: str) -> tuple[int, int]:
    """'ctrl+alt+shift+f12' -> (modifiers, virtual-key). Raises ValueError."""
    parts = [p.strip().lower() for p in (text or "").split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    key = parts[-1]
    mods = 0
    for m in parts[:-1]:
        if m not in _MODS:
            raise ValueError(f"unknown modifier {m!r} (use ctrl, alt, shift, win)")
        mods |= _MODS[m]
    if mods == 0:
        raise ValueError("hotkey needs at least one modifier (ctrl/alt/shift/win)")
    if len(key) >= 2 and key[0] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    else:
        raise ValueError(f"unknown key {key!r} (use f1-f24 or a letter/digit)")
    return mods, vk
