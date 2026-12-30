# SPDX-License-Identifier: AGPL-3.0-only
"""Check that a signed Windows program is the unsigned build plus a signature, and nothing else.

    python scripts/check_signed_exe.py UNSIGNED.exe SIGNED.exe

Signing changes three things in a program file: the checksum field, the address of the
signature, and the signature itself at the end (after up to 7 zero bytes of padding).
Everything else must be identical. It does not check who signed the file.
"""
import struct
import sys


def _fields(data):
    """Return (checksum offset, security directory offset) of a PE file."""
    if data[:2] != b"MZ" or len(data) < 0x40:
        raise ValueError("not a Windows program")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("not a Windows program")
    optional = pe + 24
    magic = struct.unpack_from("<H", data, optional)[0]
    directories = {0x10B: 96, 0x20B: 112}.get(magic)
    if directories is None:
        raise ValueError("unknown program format")
    return optional + 64, optional + directories + 4 * 8


def check(unsigned, signed):
    """Raise ValueError unless signed is unsigned plus one signature block."""
    checksum, security = _fields(unsigned)
    if _fields(signed) != (checksum, security):
        raise ValueError("the program headers differ")
    if unsigned[security:security + 8] != bytes(8):
        raise ValueError("the unsigned file already has a signature")
    start, size = struct.unpack_from("<II", signed, security)
    if not start or not size:
        raise ValueError("the signed file has no signature")
    if start + size != len(signed):
        raise ValueError("there is extra data after the signature")
    if start != (len(unsigned) + 7) // 8 * 8:
        raise ValueError("the program length differs")

    expected = bytearray(unsigned) + bytes(start - len(unsigned))
    actual = bytearray(signed[:start])
    for data in (expected, actual):
        data[checksum:checksum + 4] = bytes(4)
        data[security:security + 8] = bytes(8)
    if expected != actual:
        raise ValueError("the program contents differ")


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    try:
        with open(argv[1], "rb") as a, open(argv[2], "rb") as b:
            check(a.read(), b.read())
    except ValueError as error:
        print(f"FAILED: {error}")
        return 1
    print("OK: the signed program is the unsigned build plus a signature.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
