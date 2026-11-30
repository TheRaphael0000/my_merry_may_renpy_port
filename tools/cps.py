"""CPS decompression for KID PS2 image files.

KID wraps compressed TIM2/OGDT payloads in a 4-byte header:

    bytes 0..2 : decompressed size, big-endian 24-bit
    byte  3    : flags / version

The compressed stream starts at offset 3 and consists of:

* literal runs: ``len = byte + 1`` followed by that many raw bytes
* back-references: byte with bit 7 set, followed by one extra byte::

      offset = 1 + ((byte & 0x03) << 8 | next)
      length = ((byte & 0x7C) >> 2) + 3

This is the KID CPS variant documented in format research; it is implemented
here from scratch so the public repository stays free of third-party code.
"""

from __future__ import annotations


class CPSError(ValueError):
    """Raised when a CPS stream is malformed."""


def decompressed_size(raw: bytes) -> int:
    """Read the declared output size from a CPS header."""
    if len(raw) < 4:
        raise CPSError("CPS header is truncated")
    return int.from_bytes(raw[:3], "big")


def is_cps_image(raw: bytes) -> bool:
    """True if *raw* is a CPS-wrapped TIM2/OGDT image."""
    return len(raw) >= 8 and raw[4:8] in (b"TIM2", b"ogdt")


def candidate_offsets(raw: bytes, magic: bytes) -> list[int]:
    """Find offsets where *magic* sits at +4 (a plausible CPS header)."""
    offsets: list[int] = []
    pos = raw.find(magic, 4)
    while pos >= 0:
        offsets.append(pos - 4)
        pos = raw.find(magic, pos + 1)
    return offsets


def decompress(raw: bytes) -> bytes:
    """Decompress a CPS buffer, returning the raw TIM2/OGDT payload."""
    if not is_cps_image(raw):
        raise CPSError("not a CPS-wrapped KID image")

    expected = decompressed_size(raw)
    if expected <= 0 or expected > 256 * 1024 * 1024:
        raise CPSError(f"implausible decompressed size {expected}")

    src = raw[3:]
    out = bytearray()
    cursor = 0
    while cursor < len(src):
        token = src[cursor]
        if token & 0x80:
            if cursor + 1 >= len(src):
                raise CPSError("incomplete back-reference")
            offset = 1 + ((token & 0x03) << 8 | src[cursor + 1])
            length = ((token & 0x7C) >> 2) + 3
            cursor += 2
            if offset > len(out):
                raise CPSError("back-reference precedes output start")
            if len(out) + length > expected:
                raise CPSError("back-reference exceeds declared output size")
            start = len(out) - offset
            for i in range(length):
                out.append(out[start + i])
        else:
            length = token + 1
            cursor += 1
            if cursor + length > len(src):
                # Some encoders pad the tail; use whatever is available.
                length = len(src) - cursor
            if len(out) + length > expected:
                if token == 0:
                    break
                raise CPSError("literal run exceeds declared output size")
            out.extend(src[cursor : cursor + length])
            cursor += length

        if len(out) >= expected:
            break

    if len(out) != expected:
        raise CPSError(f"decompressed to {len(out)} bytes, expected {expected}")
    return bytes(out)
