"""Decoder for PS2 TIM2 textures used by KID visual novels.

Implemented from the TIM2 format specification and format research; no
third-party source code is included.  CPS decompression is handled by
``cps.py`` before this decoder is called.
"""

from __future__ import annotations

import struct
from typing import Iterator

from PIL import Image

MAGIC = b"TIM2"
SWIZZLE_W = 16
SWIZZLE_H = 8


def _u16(data: bytes, off: int) -> int:
    return struct.unpack_from("<H", data, off)[0]


def _u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def _u64(data: bytes, off: int) -> int:
    return struct.unpack_from("<Q", data, off)[0]


def _expand5(value: int) -> int:
    return min(255, (value * 255 + 15) // 31)


def _fix_alpha(value: int) -> int:
    return min(255, value * 255 // 128)


def _read_color(raw: bytes, order: str) -> tuple[int, int, int, int]:
    """Decode one palette/direct color entry."""
    if len(raw) == 2:
        if order == "be":
            px = (raw[0] << 8) | raw[1]
        else:
            px = raw[0] | (raw[1] << 8)
        return (
            _expand5(px & 0x1F),
            _expand5((px >> 5) & 0x1F),
            _expand5((px >> 10) & 0x1F),
            255 if px & 0x8000 else 0,
        )
    if len(raw) == 3:
        return raw[0], raw[1], raw[2], 255
    if len(raw) == 4:
        return raw[0], raw[1], raw[2], raw[3]
    raise ValueError(f"unsupported color size {len(raw)}")


def _delinearize(palette: list[tuple[int, int, int, int]]) -> None:
    """Undo the 8x2 interleaving used by PS2 palettes."""
    out = list(palette)
    i = 0
    for part in range(len(palette) // 32):
        for block in range(2):
            for stripe in range(2):
                for color in range(8):
                    src = part * 32 + block * 8 + stripe * 16 + color
                    if src < len(palette):
                        out[i] = palette[src]
                    i += 1
    palette[:] = out


def _unswizzle(
    src: bytes | list[int], width: int, height: int, unit: int
) -> bytes | list[int]:
    if unit == 1:
        result: bytes | list[int] = bytearray(len(src))
    else:
        result = [0] * (len(src) // unit)
    inp = 0
    for y in range(0, height, SWIZZLE_H):
        for x in range(0, width, SWIZZLE_W):
            for ty in range(SWIZZLE_H):
                for tx in range(SWIZZLE_W):
                    px, py = x + tx, y + ty
                    if px >= width or py >= height or inp >= len(src):
                        inp += 1
                        continue
                    if unit == 1:
                        result[py * width + px] = src[inp]  # type: ignore[index]
                    else:
                        result[py * width + px] = src[inp : inp + unit]  # type: ignore[index]
                    inp += 1
    return bytes(result) if unit == 1 else result


def _decode_frame(
    data: bytes, offset: int, fix_alpha: bool, color16_order: str
) -> tuple[list[Image.Image], int]:
    total_size = _u32(data, offset)
    palette_size = _u32(data, offset + 4)
    image_size = _u32(data, offset + 8)
    header_size = _u16(data, offset + 12)
    colors = _u16(data, offset + 14)
    clut_type = data[offset + 18]
    bpp = data[offset + 19]
    width = _u16(data, offset + 20)
    height = _u16(data, offset + 22)
    tex0 = _u64(data, offset + 24)

    bpp_bits = {1: 16, 2: 24, 3: 32, 4: 4, 5: 8}.get(bpp)
    if bpp_bits is None:
        raise ValueError(f"unsupported TIM2 bpp code {bpp}")
    if not (0 < width <= 4096 and 0 < height <= 4096):
        raise ValueError(f"bad TIM2 dimensions {width}x{height}")
    if header_size < 48 or total_size < header_size + image_size + palette_size:
        raise ValueError("inconsistent TIM2 picture sizes")

    img_start = offset + header_size
    pal_start = img_start + image_size
    if pal_start + palette_size > len(data):
        raise ValueError("TIM2 picture block exceeds buffer")

    indexed = bpp_bits <= 8
    color_size = (clut_type & 0x07) + 1 if indexed else bpp_bits // 8
    pixel_unit = 1 if bpp_bits in (4, 8) else color_size

    pixels = data[img_start:pal_start]
    swizzled = bool(tex0 & (1 << 55))
    if swizzled and len(pixels) >= width * height * pixel_unit:
        pixels = _unswizzle(pixels, width, height, pixel_unit)  # type: ignore[assignment]

    palettes: list[list[tuple[int, int, int, int]]] = []
    if indexed:
        entry_size = colors * color_size
        if entry_size <= 0:
            raise ValueError("TIM2 palette has zero entries")
        count = palette_size // entry_size
        for bank in range(count):
            start = pal_start + bank * entry_size
            palette = [
                _read_color(data[start + i : start + i + color_size], color16_order)
                for i in range(0, entry_size, color_size)
            ]
            if color_size == 4 and fix_alpha:
                palette = [
                    (r, g, b, _fix_alpha(a)) for r, g, b, a in palette
                ]
            if bpp_bits == 8 and not (clut_type & 0x80):
                _delinearize(palette)
            palettes.append(palette)
        if not palettes:
            raise ValueError("TIM2 indexed image has no palette")

    results: list[Image.Image] = []
    banks = len(palettes) if bpp_bits == 8 else 1
    for bank in range(banks):
        palette = palettes[bank] if palettes else []
        out = bytearray(width * height * 4)
        for y in range(height):
            row = y * width
            for x in range(width):
                pos = row + x
                if bpp_bits == 4:
                    byte = pixels[pos >> 1]
                    index = (byte & 0x0F) if (x & 1) == 0 else (byte >> 4)
                    color = palette[index] if index < len(palette) else (0, 0, 0, 0)
                elif bpp_bits == 8:
                    index = pixels[pos]
                    color = palette[index] if index < len(palette) else (0, 0, 0, 0)
                else:
                    start = pos * color_size
                    color = _read_color(pixels[start : start + color_size], color16_order)
                    if color_size == 4 and fix_alpha:
                        color = (color[0], color[1], color[2], _fix_alpha(color[3]))
                o = pos * 4
                out[o : o + 4] = bytes(color)
        results.append(Image.frombytes("RGBA", (width, height), bytes(out)))

    return results, offset + total_size


def decode(data: bytes, fix_alpha: bool = True, color16_order: str = "be") -> list[Image.Image]:
    """Decode every picture in a TIM2 buffer."""
    if not data.startswith(MAGIC):
        raise ValueError("not a TIM2 buffer")
    version, count = _u16(data, 4), _u16(data, 6)
    if version > 4:
        raise ValueError(f"unsupported TIM2 version {version}")
    if count <= 0:
        raise ValueError("TIM2 has no pictures")

    images: list[Image.Image] = []
    offset = 16
    for _ in range(count):
        decoded, offset = _decode_frame(data, offset, fix_alpha, color16_order)
        images.extend(decoded)
    return images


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
            except (ValueError, IndexError, struct.error) as exc:
                print(f"skip {path.name}#{index}: {exc}")
