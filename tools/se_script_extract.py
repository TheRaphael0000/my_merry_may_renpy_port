#!/usr/bin/env python3
"""Render the script's sound effects (``op 0x41`` / ``op 0x49``) to OGG.

``oscrSeSta`` passes its first operand straight to ``vab_set2``, which indexes
the ``vab_data`` table (the same 8-byte (group, head, sequ, body) entries used
for BGM).  Entries 31..160 are one-shot SE banks: a small HD with a single VAG
tone, a tiny ``Sesq`` sequence and the VAG sample data.  We decode the sample
itself, which is the effect the script asks for.

Output goes to ``work/converted/se_script`` and build.py copies it into the
(gitignored) ``game/assets/se`` folder.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import iecs
from elf import ELF32
from iso9660 import ISO9660
from render_bgm import file_name, load_table
from se_extract import fade_edges, to_ogg, write_wav


def used_ids(scenes_dir: Path) -> set[int]:
    ids: set[int] = set()
    for path in scenes_dir.glob("*.json"):
        ir = json.loads(path.read_text(encoding="utf-8"))
        for node in ir.get("nodes", []):
            if node.get("kind") != "command":
                continue
            if node.get("op") in (0x41, 0x49):
                operands = node.get("operands") or []
                if operands:
                    ids.add(int(operands[0]))
    return ids


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--scenes-dir", type=Path, default=Path("work/scenes"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/se_script"))
    args = parser.parse_args()

    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is required to encode the sound effects")

    table = load_table(ELF32(args.elf))
    ids = sorted(used_ids(args.scenes_dir))
    if not ids:
        raise SystemExit("no SeSta commands in the decoded scenes")

    args.out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}
    with ISO9660(args.iso) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        for se_id in ids:
            if se_id < 0 or se_id >= len(table):
                print(f"se {se_id}: outside vab_data; skipped")
                continue
            _group, head, _sequ, body = table[se_id]
            try:
                hd = iso.read_file(entries[file_name(head).upper()])
                bd = iso.read_file(entries[file_name(body).upper()])
            except KeyError:
                print(f"se {se_id}: files missing; skipped")
                continue
            bank = iecs.parse_hd(hd)
            if not bank.vags:
                print(f"se {se_id}: no VAG tone; skipped")
                continue
            vag = bank.vags[0]
            end = vag.end if vag.end is not None else len(bd)
            try:
                pcm, flags = iecs.decode_vag(bd[vag.offset:end])
            except Exception as exc:  # noqa: BLE001 - report and continue
                print(f"se {se_id}: {exc}; skipped")
                continue
            pcm, _loop_start, _loop_end = iecs.vag_playable(pcm, flags, vag.loop)
            if not len(pcm):
                print(f"se {se_id}: empty after trimming; skipped")
                continue
            rate = vag.rate or 48000
            pcm = fade_edges(pcm, rate)
            wav = args.out / f"se_{se_id:03d}.wav"
            write_wav(wav, pcm, rate)
            ogg = args.out / f"se_{se_id:03d}.ogg"
            if not to_ogg(wav, ogg):
                raise SystemExit("ffmpeg failed")
            wav.unlink(missing_ok=True)
            manifest[str(se_id)] = {
                "file": ogg.name,
                "duration": round(len(pcm) / rate, 3),
                "rate": rate,
            }
            print(f"se {se_id:3d}: {len(pcm) / rate:.3f}s -> {ogg.name}")

    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"{len(manifest)} script sound effects -> {args.out}")


if __name__ == "__main__":
    main()
