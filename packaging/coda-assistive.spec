# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
# PyInstaller one-file build of CodaAssistive.exe:
#   pyinstaller packaging/coda-assistive.spec --noconfirm --distpath dist --workpath build
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).resolve().parent

datas, binaries, hiddenimports = [], [], []
for pkg in (
    "uiautomation",
    "comtypes",
    "sounddevice",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "tokenizers",
    "av",
    "huggingface_hub",
):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += ["tkinter", "coda_assistive.ui.window", "coda_assistive.config"]

a = Analysis(
    [str(root / "packaging" / "coda_assistive_entry.py")],
    pathex=[str(root / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "test"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CodaAssistive",
    console=False,
    upx=False,
    debug=False,
)
