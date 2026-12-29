#!/usr/bin/env python3
"""Says whether two Mach-O files (one architecture, 64 bit) are the same apart from what a second build of the same source changes:
the UUID that the linker gives every build, and the ad hoc signature, which hashes the header with that UUID.

  same-code.py <old binary> <new binary>      exit 0: the same, 1: other bytes differ too
"""
import struct
import sys

MAGIC_64, LC_CODE_SIGNATURE, LC_UUID, HEADER = 0xFEEDFACF, 0x1D, 0x1B, 32


def without_uuid_and_signature(data: bytes) -> bytes:
    if struct.unpack_from("<I", data)[0] != MAGIC_64:
        raise ValueError("not a Mach-O file with one 64-bit architecture")
    result, offset, end = bytearray(data), HEADER, len(data)
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        command, size = struct.unpack_from("<II", data, offset)
        if command == LC_UUID:
            result[offset + 8:offset + 24] = bytes(16)
        elif command == LC_CODE_SIGNATURE:
            start, length = struct.unpack_from("<II", data, offset + 8)
            if start + length != len(data):  # anything after it would be left out unseen
                raise ValueError("the signature is not at the end of the file")
            end = start
        offset += size
    return bytes(result[:end])


def main() -> int:
    old, new = (open(path, "rb").read() for path in sys.argv[1:3])
    if old == new:
        print("binary: the same, byte for byte")
        return 0
    a, b = without_uuid_and_signature(old), without_uuid_and_signature(new)
    if a == b:
        print("binary: the same code and data; only the build's UUID and the ad hoc signature over it differ")
        return 0
    differing = sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b))
    print(f"binary: DIFFERENT, {differing} bytes besides the UUID and the signature")
    return 1


if __name__ == "__main__":
    sys.exit(main())
