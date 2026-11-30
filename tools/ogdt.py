"""Decoder for KID's ``ogdt`` tiled image format (PS2).

Implemented from the format specification; CPS decompression is handled by
``cps.py`` before this decoder is called.
"""

from __future__ import annotations

import struct
from typing import Iterator

from PIL import Image

from tim2 import _delinearize, _expand5, _fix_alpha

MAGIC = b"ogdt"


def _decode_5551(raw: bytes) -> tuple[int, int, int, int]:
    px = raw[0] | (raw[1] << 8)
    return (
        _expand5(px & 0x1F),
        _expand5((px >> 5) & 0x1F),
        _expand5((px >> 10) & 0x1F),
        255 if px & 0x8000 else 0,
    )


def decode(data: bytes, fix_alpha: bool = True) -> list[Image.Image]:
    """Decode an ogdt payload into a single composited RGBA image."""
    if not data.startswith(MAGIC):
        raise ValueError("not an ogdt buffer")
    fmt = struct.unpack_from("<I", data, 4)[0]
    tile_w, tile_h = struct.unpack_from("<HH", data, 8)
    cols, rows = data[12], data[14]
    frames = cols * rows
    if not (0 < tile_w <= 4096 and 0 < tile_h <= 4096 and frames > 0):
        raise ValueError(f"bad ogdt geometry {tile_w}x{tile_h}, {cols}x{rows}")

    pixels_per_frame = tile_w * tile_h
    pixel_start = 32
    clut_start = 48 + frames * (
        pixels_per_frame // 2 if fmt == 0x14 else pixels_per_frame
    )

    palette: list[tuple[int, int, int, int]] = []
    if fmt in (0x13, 0x14):
        size = 4
        end = clut_start + 256 * size
        if end > len(data):
            raise ValueError("ogdt CLUT is truncated")
        palette = [
            (
                data[clut_start + i * 4],
                data[clut_start + i * 4 + 1],
                data[clut_start + i * 4 + 2],
                _fix_alpha(data[clut_start + i * 4 + 3]) if fix_alpha else data[clut_start + i * 4 + 3],
            )
            for i in range(256)
        ]
        if fmt == 0x13:
            _delinearize(palette)
        unit = 1
    elif fmt == 0:
        unit = 4
    elif fmt in (1, 2):
        available = len(data) - pixel_start
        per_pixel = available // (frames * pixels_per_frame)
        unit = 3 if per_pixel >= 3 else 2
        if fmt == 2:
            unit = 2
    else:
        raise ValueError(f"unsupported ogdt format 0x{fmt:X}")

    width, height = tile_w * cols, tile_h * rows
    out = bytearray(width * height * 4)
    for frame in range(frames):
        tile_x = (frame % cols) * tile_w
        tile_y = (frame // cols) * tile_h
        start = pixel_start + frame * pixels_per_frame * unit
        if start + pixels_per_frame * unit > len(data):
            raise ValueError("ogdt pixel data is truncated")
        for ty in range(tile_h):
            dest = ((tile_y + ty) * width + tile_x) * 4
            src = start + ty * tile_w * unit
            for tx in range(tile_w):
                if unit == 1:
                    color = palette[data[src + tx]]
                elif unit == 2:
                    color = _decode_5551(data[src + tx * 2 : src + tx * 2 + 2])
                elif unit == 3:
                    p = src + tx * 3
                    color = (data[p], data[p + 1], data[p + 2], 255)
                else:
                    p = src + tx * 4
                    color = (
                        data[p],
                        data[p + 1],
                        data[p + 2],
                        _fix_alpha(data[p + 3]) if fix_alpha else data[p + 3],
                    )
                out[dest : dest + 4] = bytes(color)
                dest += 4

    return [Image.frombytes("RGBA", (width, height), bytes(out))]


def iter_images(root: str) -> Iterator[tuple[str, list[Image.Image]]]:
    from pathlib import Path

    import cps

    for path in sorted(Path(root).rglob("*")):
        if not path.is_file():
            continue
        raw = path.read_bytes()
        payloads = []
        if raw[:4] == MAGIC:
            payloads.append(raw)
        else:
            for off in cps.candidate_offsets(raw, MAGIC):
                try:
                    payloads.append(cps.decompress(raw[off:]))
                except cps.CPSError:
                    continue
        for index, payload in enumerate(payloads):
            try:
                yield f"{path.as_posix()}#{index}", decode(payload)
            except (ValueError, struct.error, IndexError) as exc:
                print(f"skip {path.name}#{index}: {exc}")
