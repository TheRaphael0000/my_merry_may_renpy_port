# Image formats in `MyMerryMay_EN.iso`

All KID images in `A000`/`A020` are CPS-compressed. Conversion is:
`raw file → CPS decompress → TIM2 or ogdt decode → RGBA PNG`.

## CPS wrapper

```
offset 0..2 : uncompressed size, big-endian 24-bit
offset 3    : flags/version
offset 4..  : compressed stream (often "TIM2"/"ogdt" appears at offset 4)
```

Detection therefore looks for `TIM2`/`ogdt` at offset 4. A file may contain several
concatenated CPS blocks (e.g. `A009`), so `cps.candidate_offsets()` scans for all
plausible headers and keeps only streams that decompress cleanly.

Stream encoding:

- literal run: `byte < 0x80`, copy `byte + 1` raw bytes
- back-reference: `byte >= 0x80`, next byte supplies the low 8 bits of the distance:

```
distance = 1 + ((byte & 0x03) << 8 | next_byte)
length   = ((byte & 0x7C) >> 2) + 3
```

## TIM2

Header: `"TIM2"`, u16 LE version (4 here), u16 LE picture count, 8 reserved bytes.
Each picture has a 48-byte header:

| offset | field |
| --- | --- |
| +0  | u32 total size (header + image + palette) |
| +4  | u32 palette size |
| +8  | u32 image size |
| +12 | u16 header size |
| +14 | u16 palette color count |
| +16 | u8 paletted |
| +17 | u8 mipmap count |
| +18 | u8 clut type (bit 0x80 = linear palette) |
| +19 | u8 bpp code |
| +20 | u16 width |
| +22 | u16 height |
| +24 | u64 GS tex0 (bit 55 = 16x8 swizzled pixels) |

bpp codes: 1 = RGBA5551, 2 = RGB888, 3 = RGBA8888, 4 = indexed4, 5 = indexed8.

Notes:

- 4-bit indices are packed **low nibble first** (even x uses bits 0..3).
- Palettes may be 16-bit RGBA5551, 24-bit RGB or 32-bit RGBA.
- Indexed8 palettes with non-linear clut type use an 8x2 block de-interleave.
- PS2 alpha is 0..128; scale to 0..255 for 32-bit colors/palettes.

## ogdt

```
+0  "ogdt"
+4  u32 format
+8  u16 tile width
+10 u16 tile height
+12 u8 columns
+14 u8 rows
+32 tile data (row-major tiles)
+48 + frames * pixels_per_frame : CLUT (indexed formats only)
```

Formats seen in this ISO: `1`/`2` = 16-bit RGBA5551 or 24-bit RGB (determined from
payload size), `0x13` = indexed8, `0x14` = indexed4. Indexed8 CLUTs use the same 8x2
de-interleave as TIM2.

## Validation

`tools/convert_images.py` converted all 63 extracted image-bearing files into 81 PNGs
without errors. A local, unlicensed reference decoder (`malucard/kidfile`, kept only in
gitignored `work/`) was used as an oracle:

- ogdt indexed8 (`A005`) — byte-identical output.
- TIM2 indexed8 (`A01C`) — byte-identical output.
- TIM2 indexed4 (`A002`) — intentionally different: the oracle copies the low nibble
  into both pixels of each byte; our decoder uses low/high nibbles, which matches the
  other known KID decoder and yields cleaner glyph shapes.
