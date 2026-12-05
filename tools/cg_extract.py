"""Extract background/CG images addressed by ``LOC_MMM_BG_R00``.

The script command ``BgDispEx`` (opcode 0x2E) carries a 16-bit CG id.  The
engine resolves it through ``LOC_MMM_BG_R00``, an array of ``(offset, size)``
pairs into the packed archive ``A000\\A014.``; every entry is a CPS-compressed
``ogdt`` (occasionally ``TIM2``) image.

This tool reads the ELF symbol table to locate the array, slices the archive
from the user's own ISO, decodes each image and writes PNGs plus a manifest.
It ships no game data: everything is produced from the caller's ISO/ELF.

Decoding runs in a process pool (``--jobs``, default: all cores) because the
CPS/ogdt decoders are pure Python and the archive has hundreds of images.

Example:
    python tools/cg_extract.py \
        --iso MyMerryMay_EN.iso \
        --elf work/iso/SLPS_251.92 \
        --out work/converted/cg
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

import cps
import ogdt
import tim2

TABLE_SYMBOL = "LOC_MMM_BG_R00"
DEFAULT_ARCHIVE = "A000\\A014."
ENTRY_SIZE = 8

_ISO: ISO9660 | None = None
_ENTRY: Entry | None = None
_TABLE: list[tuple[int, int]] = []
_OUT: Path | None = None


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


def _setup(iso: ISO9660, entry: Entry, table: list[tuple[int, int]], out: Path) -> None:
    global _ISO, _ENTRY, _TABLE, _OUT
    _ISO = iso
    _ENTRY = entry
    _TABLE = table
    _OUT = out


def _init_worker(
    iso_path: str,
    archive: str,
    table: list[tuple[int, int]],
    out: str,
) -> None:
    iso = ISO9660(iso_path)
    entry = next((e for e in iso.list_files() if e.path.upper() == archive.upper()), None)
    if entry is None:
        raise SystemExit(f"archive {archive!r} not found on the ISO")
    _setup(iso, entry, table, Path(out))


def _extract_cg(cg: int) -> tuple[int, int, int, list[tuple[str, int, int]], str | None]:
    """Decode one CG; return ``(id, offset, size, frames, error)``."""
    assert _ISO is not None and _ENTRY is not None and _OUT is not None
    offset, size = _TABLE[cg]
    if size == 0 or offset + size > _ENTRY.size:
        return cg, offset, size, [], None
    blob = _ISO.read_file(_ENTRY, offset, size)
    try:
        frames = decode_entry(blob)
    except Exception as exc:  # noqa: BLE001 - keep going
        return cg, offset, size, [], f"{type(exc).__name__}: {exc}"
    written: list[tuple[str, int, int]] = []
    for frame, image in enumerate(frames):
        name = f"cg_{cg:03d}_{frame:02d}.png"
        image.save(_OUT / name)
        written.append((name, image.width, image.height))
    return cg, offset, size, written, None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--archive", default=DEFAULT_ARCHIVE, help="disc path of the packed CG archive")
    parser.add_argument("--out", type=Path, default=Path("work/converted/cg"))
    parser.add_argument("--ids", type=int, nargs="*", help="only these CG ids (default: all)")
    parser.add_argument("--limit", type=int, help="stop after N decoded images")
    parser.add_argument(
        "--jobs",
        type=int,
        default=os.cpu_count() or 1,
        help="parallel workers (default: all CPU cores; 1 = sequential)",
    )
    args = parser.parse_args()

    table = load_table(ELF32(args.elf))
    args.out.mkdir(parents=True, exist_ok=True)

    with ISO9660(args.iso) as iso:
        entry = next((e for e in iso.list_files() if e.path.upper() == args.archive.upper()), None)
        if entry is None:
            raise SystemExit(f"archive {args.archive!r} not found on the ISO")

        ids = [int(c) for c in (args.ids if args.ids else range(len(table)))]
        failed = 0
        valid_ids: list[int] = []
        for cg in ids:
            if 0 <= cg < len(table):
                valid_ids.append(cg)
            else:
                print(f"cg {cg}: out of range", file=sys.stderr)
                failed += 1
        ids = valid_ids

        manifest: dict[str, dict[str, object]] = {}
        ok = 0
        jobs = max(1, args.jobs)
        sequential = jobs == 1 or len(ids) < 4 or args.limit is not None

        results = []
        if sequential:
            _setup(iso, entry, table, args.out)
            decoded = 0
            for cg in ids:
                result = _extract_cg(cg)
                results.append(result)
                if result[4] is None and result[3]:
                    decoded += 1
                    if args.limit is not None and decoded >= args.limit:
                        break
        else:
            with concurrent.futures.ProcessPoolExecutor(
                max_workers=min(jobs, len(ids)),
                initializer=_init_worker,
                initargs=(str(args.iso), args.archive, table, str(args.out)),
            ) as pool:
                results = list(pool.map(_extract_cg, ids, chunksize=4))

        for cg, offset, size, written, error in results:
            if error is not None:
                print(f"cg {cg:3d} @ {offset:#x} (+{size}): FAIL {error}")
                failed += 1
                continue
            if not written:
                continue
            for name, width, height in written:
                manifest[str(cg)] = {
                    "file": name,
                    "width": width,
                    "height": height,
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
