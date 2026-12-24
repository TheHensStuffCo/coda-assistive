# SPDX-License-Identifier: AGPL-3.0-only
import pytest

from coda_assistive import config


def test_defaults_and_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_path", lambda: str(tmp_path / "config.json"))
    cfg = config.load_config()
    assert cfg == config.DEFAULTS
    cfg["model"] = "small.en"
    path = config.save_config(cfg)
    assert path.endswith("config.json")
    assert config.load_config()["model"] == "small.en"


def test_corrupt_config_falls_back(tmp_path, monkeypatch):
    p = tmp_path / "config.json"
    p.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(config, "config_path", lambda: str(p))
    assert config.load_config() == config.DEFAULTS


def test_parse_hotkey():
    assert config.parse_hotkey("ctrl+alt+shift+f12") == (0x0002 | 0x0001 | 0x0004, 0x7B)
    assert config.parse_hotkey("Ctrl + Shift + F1") == (0x0006, 0x70)
    assert config.parse_hotkey("win+alt+k") == (0x0008 | 0x0001, ord("K"))
    with pytest.raises(ValueError):
        config.parse_hotkey("f12")  # no modifier
    with pytest.raises(ValueError):
        config.parse_hotkey("ctrl+alt+banana")
