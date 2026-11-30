"""Extract background/CG images addressed by ``LOC_MMM_BG_R00``.

The script command ``BgDispEx`` (opcode 0x2E) carries a 16-bit CG id.  The
engine resolves it through ``LOC_MMM_BG_R00``, an array of ``(offset, size)``
pairs into the packed archive ``A000\\A014.``; every entry is a CPS-compressed
``ogdt`` (occasionally ``TIM2``) image.

This tool reads the ELF symbol table to locate the array, slices the archive
from the user's own ISO, decodes each image and writes PNGs plus a manifest.
It ships no game data: everything is produced from the caller's ISO/ELF.

Example:
    python tools/cg_extract.py \
        --iso MyMerryMay_EN.iso \
        --elf work/iso/SLPS_251.92 \
        --out work/converted/cg
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from elf import ELF32
from iso9660 import ISO9660

import cps
import ogdt
import tim2

TABLE_SYMBOL = "LOC_MMM_BG_R00"
DEFAULT_ARCHIVE = "A000\\A014."
ENTRY_SIZE = 8


def load_table(elf: ELF32, symbol: str = TABLE_SYMBOL) -> list[tuple[int, int]]:
    sym = next((s for s in elf.symbols() if s.name == symbol), None)
    if sym is None or sym.size == 0:
        raise ValueError(f"symbol {symbol!r} not found in ELF")
    count = sym.size // ENTRY_SIZE
    raw = elf.read_vaddr(sym.value, count * ENTRY_SIZE)
    entries: list[tuple[int, int]] = []
    for i in range(count):
        offset, size = int.from_bytes(raw[i * 8 : i * 8 + 4], "little"), int.from_bytes(
            raw[i * 8 + 4 : i * 8 + 8], "little"
        )
        entries.append((offset, size))
    return entries


def decode_entry(blob: bytes):
    if blob[4:8] in (b"TIM2", b"ogdt"):
        payload = cps.decompress(blob)
    elif blob[:4] in (b"TIM2", b"ogdt"):
        payload = blob
    else:
        raise ValueError("not a CPS/TIM2/ogdt image")
    if payload[:4] == b"TIM2":
        return tim2.decode(payload)
    return ogdt.decode(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--archive", default=DEFAULT_ARCHIVE, help="disc path of the packed CG archive")
    parser.add_argument("--out", type=Path, default=Path("work/converted/cg"))
    parser.add_argument("--ids", type=int, nargs="*", help="only these CG ids (default: all)")
    parser.add_argument("--limit", type=int, help="stop after N decoded images")
    args = parser.parse_args()

    table = load_table(ELF32(args.elf))
    args.out.mkdir(parents=True, exist_ok=True)

    with ISO9660(args.iso) as iso:
        entry = next((e for e in iso.list_files() if e.path.upper() == args.archive.upper()), None)
        if entry is None:
            raise SystemExit(f"archive {args.archive!r} not found on the ISO")

        ids = args.ids if args.ids else range(len(table))
        manifest: dict[str, dict[str, object]] = {}
        ok = failed = 0
        for cg in ids:
            if not (0 <= cg < len(table)):
                print(f"cg {cg}: out of range", file=sys.stderr)
                failed += 1
                continue
            offset, size = table[cg]
            if size == 0 or offset + size > entry.size:
                continue
            blob = iso.read_file(entry, offset, size)
            try:
                frames = decode_entry(blob)
            except Exception as exc:  # noqa: BLE001 - keep going
                print(f"cg {cg:3d} @ {offset:#x} (+{size}): FAIL {exc}")
                failed += 1
                continue
            for frame, image in enumerate(frames):
                name = f"cg_{cg:03d}_{frame:02d}.png"
                image.save(args.out / name)
                manifest[str(cg)] = {
                    "file": name,
                    "width": image.width,
                    "height": image.height,
                    "offset": offset,
                    "size": size,
                }
            ok += 1
            if args.limit is not None and ok >= args.limit:
                break

    (args.out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"wrote {ok} images to {args.out} ({failed} failures)")


if __name__ == "__main__":
    main()
