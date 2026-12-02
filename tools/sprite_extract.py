"""Extract character body/mouth sprites addressed by ``stand_brc`` / ``LOC_KUTI_R00``.

The script's character commands carry a 16-bit sprite index.  Two tables map it
to ``(offset, size)`` pairs into packed archives:

* ``stand_brc``    (0x2d4710, 3038 entries) -> ``A000\\A018.`` (body/base art)
* ``LOC_KUTI_R00`` (0x2da620, 3038 entries) -> ``A000\\A01A.`` (mouth frames)

Every entry is a CPS-compressed ``ogdt``/``TIM2`` image.  This tool slices the
archives from the user's own ISO, decodes the frames and writes PNGs plus a
manifest.  It ships no game data.

Example:
    python tools/sprite_extract.py --iso MyMerryMay_EN.iso --elf work/iso/SLPS_251.92 --out work/converted/sprites --ids 0 1 2
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from elf import ELF32
from iso9660 import ISO9660

from cg_extract import decode_entry

BODY = ("stand_brc", "A000\\A018.")
MOUTH = ("LOC_KUTI_R00", "A000\\A01A.")
ENTRY_SIZE = 8


def load_table(elf: ELF32, symbol: str) -> list[tuple[int, int]]:
    sym = next((s for s in elf.symbols() if s.name == symbol), None)
    if sym is None or sym.size == 0:
        raise ValueError(f"symbol {symbol!r} not found in ELF")
    count = sym.size // ENTRY_SIZE
    raw = elf.read_vaddr(sym.value, count * ENTRY_SIZE)
    return [
        (int.from_bytes(raw[i * 8 : i * 8 + 4], "little"), int.from_bytes(raw[i * 8 + 4 : i * 8 + 8], "little"))
        for i in range(count)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/sprites"))
    parser.add_argument("--ids", type=int, nargs="*", help="sprite indices (default: all non-empty)")
    parser.add_argument("--scenes-dir", type=Path, help="collect only sprite ids referenced by decoded scene JSONs")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    if args.scenes_dir:
        used: set[int] = set()
        for path in args.scenes_dir.glob("*.json"):
            ir = json.loads(path.read_text(encoding="utf-8"))
            for node in ir.get("nodes", []):
                if node.get("kind") != "command":
                    continue
                op = node.get("op")
                ops = node.get("operands") or []
                if op in (0x04, 0x05) and len(ops) > 1:
                    used.add(ops[1] & 0xFFFF)
                elif op == 0x40 and len(ops) > 1:
                    used.add(ops[1] & 0xFFFF)
                elif op == 0x3C and ops:
                    # ViewBgChar: low half is the sprite, but bit 15 is a
                    # "no character" flag rather than an index.
                    sprite = ops[0] & 0xFFFF
                    if not (sprite & 0x8000):
                        used.add(sprite)
        args.ids = sorted(used)

    elf = ELF32(args.elf)
    tables = {
        "body": (load_table(elf, BODY[0]), BODY[1]),
        "mouth": (load_table(elf, MOUTH[0]), MOUTH[1]),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, object]] = {}
    ok = failed = 0

    with ISO9660(args.iso) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        archives = {}
        for kind, (_, name) in tables.items():
            e = entries.get(name.upper())
            if e is None:
                raise SystemExit(f"archive {name!r} not found on the ISO")
            archives[kind] = e

        ids = args.ids if args.ids is not None else range(len(tables["body"][0]))
        for idx in ids:
            if not (0 <= idx < len(tables["body"][0])):
                continue
            record: dict[str, object] = {}
            try:
                for kind, (table, _) in tables.items():
                    offset, size = table[idx]
                    if size == 0:
                        continue
                    blob = iso.read_file(archives[kind], offset, size)
                    frames = decode_entry(blob)
                    name = f"{kind}_{idx:04d}_00.png"
                    frames[0].save(args.out / name)
                    record[kind] = {
                        "file": name,
                        "width": frames[0].width,
                        "height": frames[0].height,
                        "offset": offset,
                        "size": size,
                    }
            except Exception as exc:  # noqa: BLE001 - keep going
                print(f"sprite {idx}: FAIL {exc}", file=sys.stderr)
                failed += 1
                continue
            if record:
                manifest[str(idx)] = record
                ok += 1
            if args.limit is not None and ok >= args.limit:
                break

    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {ok} sprite pairs to {args.out} ({failed} failures)")


if __name__ == "__main__":
    main()
