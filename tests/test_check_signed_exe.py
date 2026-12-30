# SPDX-License-Identifier: AGPL-3.0-only
"""The release check that a signed program is the unsigned build plus a signature."""
import importlib.util
import pathlib
import struct
import sys

import pytest

sys.dont_write_bytecode = True          # no __pycache__ in scripts/
_PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "check_signed_exe.py"
_spec = importlib.util.spec_from_file_location("check_signed_exe", _PATH)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

PE = 0x80
CHECKSUM = PE + 24 + 64
SECURITY = PE + 24 + 112 + 32


def _program(length=1021):
    data = bytearray(i % 251 for i in range(length))
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, PE)
    data[PE:PE + 4] = b"PE\0\0"
    struct.pack_into("<H", data, PE + 24, 0x20B)
    data[SECURITY:SECURITY + 8] = bytes(8)
    return bytes(data)


def _sign(program, signature=b"S" * 64):
    start = (len(program) + 7) // 8 * 8
    data = bytearray(program) + bytes(start - len(program))
    struct.pack_into("<I", data, CHECKSUM, 12345)
    struct.pack_into("<II", data, SECURITY, start, len(signature))
    return bytes(data) + signature


@pytest.mark.parametrize("length", [1016, 1017, 1021, 1023])
def test_accepts_the_build_plus_a_signature(length):
    program = _program(length)
    tool.check(program, _sign(program))


@pytest.mark.parametrize("offset", [2, PE + 30, SECURITY + 8, 700, 1020])
def test_rejects_one_changed_byte(offset):
    program = _program()
    signed = bytearray(_sign(program))
    signed[offset] ^= 1
    with pytest.raises(ValueError):
        tool.check(program, bytes(signed))


def test_rejects_nonzero_padding():
    program = _program(1021)
    signed = bytearray(_sign(program))
    signed[1022] = 1
    with pytest.raises(ValueError):
        tool.check(program, bytes(signed))


def test_rejects_unsigned_other_length_extra_data_and_non_programs():
    program = _program()
    with pytest.raises(ValueError):
        tool.check(program, program)
    with pytest.raises(ValueError):
        tool.check(program, _sign(_program(1040)))
    with pytest.raises(ValueError):
        tool.check(program, _sign(program) + b"x")
    with pytest.raises(ValueError):
        tool.check(_sign(program), _sign(program))
    with pytest.raises(ValueError):
        tool.check(b"hello", b"hello")


def test_command_line_result(tmp_path, capsys):
    program = _program()
    (tmp_path / "a.exe").write_bytes(program)
    (tmp_path / "b.exe").write_bytes(_sign(program))
    assert tool.main(["x", str(tmp_path / "a.exe"), str(tmp_path / "b.exe")]) == 0
    assert tool.main(["x", str(tmp_path / "a.exe"), str(tmp_path / "a.exe")]) == 1
    assert "FAILED" in capsys.readouterr().out
