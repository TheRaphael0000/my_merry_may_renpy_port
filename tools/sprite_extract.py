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
import concurrent.futures
import json
import os
import sys
from pathlib import Path

from elf import ELF32
from iso9660 import Entry, ISO9660

from cg_extract import decode_entry

BODY = ("stand_brc", "A000\\A018.")
MOUTH = ("LOC_KUTI_R00", "A000\\A01A.")
ENTRY_SIZE = 8

_ISO: ISO9660 | None = None
_TABLES: dict[str, list[tuple[int, int]]] = {}
_ARCHIVES: dict[str, Entry] = {}
_OUT: Path | None = None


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


def _setup(
    iso: ISO9660,
    tables: dict[str, list[tuple[int, int]]],
    archives: dict[str, Entry],
    out: Path,
) -> None:
    global _ISO, _TABLES, _ARCHIVES, _OUT
    _ISO = iso
    _TABLES = tables
    _ARCHIVES = archives
    _OUT = out


def _init_worker(
    iso_path: str,
    tables: dict[str, list[tuple[int, int]]],
    names: dict[str, str],
    out: str,
) -> None:
    iso = ISO9660(iso_path)
    entries = {e.path.upper(): e for e in iso.list_files()}
    archives = {kind: entries[name.upper()] for kind, name in names.items()}
    _setup(iso, tables, archives, Path(out))


def _extract_sprite(idx: int) -> tuple[int, dict[str, object], str | None]:
    """Decode one body+mouth pair to PNGs; return ``(index, record, error)``."""
    assert _ISO is not None and _OUT is not None
    record: dict[str, object] = {}
    try:
        for kind, table in _TABLES.items():
            offset, size = table[idx]
            if size == 0:
                continue
            blob = _ISO.read_file(_ARCHIVES[kind], offset, size)
            frames = decode_entry(blob)
            name = f"{kind}_{idx:04d}_00.png"
            frames[0].save(_OUT / name)
            record[kind] = {
                "file": name,
                "width": frames[0].width,
                "height": frames[0].height,
                "offset": offset,
                "size": size,
            }
    except Exception as exc:  # noqa: BLE001 - keep going
        return idx, {}, f"{type(exc).__name__}: {exc}"
    return idx, record, None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/sprites"))
    parser.add_argument("--ids", type=int, nargs="*", help="sprite indices (default: all non-empty)")
    parser.add_argument("--scenes-dir", type=Path, help="collect only sprite ids referenced by decoded scene JSONs")
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--jobs",
        type=int,
        default=os.cpu_count() or 1,
        help="parallel workers (default: all CPU cores; 1 = sequential)",
    )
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
    table_data = {kind: table for kind, (table, _name) in tables.items()}
    names = {kind: name for kind, (_table, name) in tables.items()}

    with ISO9660(args.iso) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        archives = {}
        for kind, name in names.items():
            e = entries.get(name.upper())
            if e is None:
                raise SystemExit(f"archive {name!r} not found on the ISO")
            archives[kind] = e

        ids = [int(i) for i in (args.ids if args.ids is not None else range(len(tables["body"][0])))]
        ids = [i for i in ids if 0 <= i < len(tables["body"][0])]
        jobs = max(1, args.jobs)
        sequential = jobs == 1 or len(ids) < 4 or args.limit is not None

        if sequential:
            _setup(iso, table_data, archives, args.out)
            for idx in ids:
                idx, record, error = _extract_sprite(idx)
                if error is not None:
                    print(f"sprite {idx}: FAIL {error}", file=sys.stderr)
                    failed += 1
                    continue
                if record:
                    manifest[str(idx)] = record
                    ok += 1
                if args.limit is not None and ok >= args.limit:
                    break
        else:
            with concurrent.futures.ProcessPoolExecutor(
                max_workers=min(jobs, len(ids)),
                initializer=_init_worker,
                initargs=(str(args.iso), table_data, names, str(args.out)),
            ) as pool:
                for idx, record, error in pool.map(_extract_sprite, ids, chunksize=16):
                    if error is not None:
                        print(f"sprite {idx}: FAIL {error}", file=sys.stderr)
                        failed += 1
                        continue
                    if record:
                        manifest[str(idx)] = record
                        ok += 1

    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {ok} sprite pairs to {args.out} ({failed} failures)")


if __name__ == "__main__":
    main()
