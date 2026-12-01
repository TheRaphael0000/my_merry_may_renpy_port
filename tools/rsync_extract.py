#!/usr/bin/env python3
"""Extract per-voice lip-sync envelopes from ``LOC_RSYNC_R00`` / A000\\A01B.

``oscrXA`` looks up ``LOC_RSYNC_R00[voice_id]`` (offset, size) and loads that
slice of A000\\A01B.  The slice is a stream of little-endian u16 amplitude
values sampled once per frame (60 Hz); the engine opens the mouth while the
value is above a threshold.  This tool writes the used envelopes as
``voice_sync.json`` for the Ren'Py mouth-flap displayable.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from elf import ELF32
from iso9660 import ISO9660

SYNC_TABLE = "LOC_RSYNC_R00"
SYNC_FILE = "A000\\A01B."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--voice-manifest", type=Path, default=Path("work/converted/voice/manifest.json"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/voice/voice_sync.json"))
    args = parser.parse_args()

    elf = ELF32(args.elf)
    symbol = next((s for s in elf.symbols() if s.name == SYNC_TABLE), None)
    if symbol is None:
        raise SystemExit(f"{SYNC_TABLE} not found in the ELF")
    raw = elf.read_vaddr(symbol.value, symbol.size)
    entries = [
        (int.from_bytes(raw[i : i + 4], "little"), int.from_bytes(raw[i + 4 : i + 8], "little"))
        for i in range(0, symbol.size, 8)
    ]

    manifest = json.loads(args.voice_manifest.read_text(encoding="utf-8"))
    wanted = sorted(int(k) for k in manifest)
    sync: dict[str, list[int]] = {}

    with ISO9660(args.iso) as iso:
        archive = next((e for e in iso.list_files() if e.path.upper() == SYNC_FILE.upper()), None)
        if archive is None:
            raise SystemExit(f"{SYNC_FILE} not found on the ISO")
        for vid in wanted:
            if vid >= len(entries):
                continue
            offset, size = entries[vid]
            if size < 2 or offset + size > archive.size:
                continue
            blob = iso.read_file(archive, offset, size & ~1)
            sync[str(vid)] = [
                int.from_bytes(blob[i : i + 2], "little") for i in range(0, len(blob), 2)
            ]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(sync, separators=(",", ":")), encoding="utf-8")
    print(f"{len(sync)} voice sync envelopes -> {args.out}")


if __name__ == "__main__":
    main()
