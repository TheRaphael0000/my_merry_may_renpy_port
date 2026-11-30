"""Build one or more Ren'Py scenes from script blocks, with merged characters.

This glues the decoders together: it resolves block addresses from
``memories_sadr``, decodes each requested block, renders it, and writes a
single ``characters.rpy`` covering every speaker in the build (a per-scene file
would lose characters used only by other scenes).

Example:
    python tools/build_game.py \
        --overlay work/iso/OLM/O1 --elf work/iso/SLPS_251.92 \
        --cg-manifest work/converted/cg/manifest.json \
        --program 1 --blocks 0,3 --game game
"""

from __future__ import annotations

import argparse
import json
import re
import struct
from pathlib import Path

from elf import ELF32
import decode_scripts as ds
import render_renpy as rr

MEMORIES_SADR = 0x2D44D0
PROGRAM_BLOCKS = 18


def parse_blocks(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a, 0), int(b, 0) + 1))
        else:
            out.append(int(part, 0))
    return sorted(set(out))


def load_blocks(elf: ELF32, program: int) -> list[int]:
    table = struct.unpack("<72I", elf.read_vaddr(MEMORIES_SADR, 72 * 4))
    return list(table[program * PROGRAM_BLOCKS : (program + 1) * PROGRAM_BLOCKS])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--elf", type=Path, required=True)
    parser.add_argument("--cg-manifest", type=Path)
    parser.add_argument("--program", type=int, default=1)
    parser.add_argument("--blocks", default="0", help="e.g. 0-17 or 0,3,5")
    parser.add_argument("--game", type=Path, default=Path("game"))
    parser.add_argument("--scene-prefix", default="p")
    args = parser.parse_args()

    elf = ELF32(args.elf)
    blocks = load_blocks(elf, args.program)
    data = args.overlay.read_bytes()
    manifest = None
    if args.cg_manifest and args.cg_manifest.exists():
        manifest = json.loads(args.cg_manifest.read_text(encoding="utf-8"))

    script_dir = args.game / "script"
    script_dir.mkdir(parents=True, exist_ok=True)

    speakers: list[str] = []
    written: list[str] = []
    for b in parse_blocks(args.blocks):
        va = blocks[b]
        nxt = blocks[b + 1] if b + 1 < PROGRAM_BLOCKS else va + 0x10000
        scene_name = f"{args.scene_prefix}{args.program}b{b:02d}"
        ir = ds.decode_overlay(
            data=data,
            start=va - ds.OVERLAY_BASE,
            end=nxt - ds.OVERLAY_BASE,
            scene=scene_name,
            source=str(args.overlay),
        )
        (Path("work") / "scenes").mkdir(parents=True, exist_ok=True)
        (Path("work") / "scenes" / f"{scene_name}.json").write_text(
            json.dumps(ir, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        out = script_dir / f"sc_{scene_name}.rpy"
        out.write_text(rr.render(ir, scene_name, manifest), encoding="utf-8")
        written.append(scene_name)

        for node in ir["nodes"]:
            if node["kind"] != "text":
                continue
            text = rr.tidy(rr.strip_ps2_markers(node.get("text") or ""))
            name = rr.speaker_name(text)
            if name and name not in speakers:
                speakers.append(name)

    # merged character definitions
    used: dict[str, str] = {}
    lines = ["# Generated character definitions.", "define narrator = Character(None)", ""]
    for name in speakers:
        safe = rr.ident(name, used)
        if safe == "narrator":
            continue
        lines.append(f'define {safe} = Character({json.dumps(name, ensure_ascii=False)})')
    lines.append("")
    (script_dir / "characters.rpy").write_text("\n".join(lines), encoding="utf-8")

    if manifest is not None:
        (script_dir / "images.rpy").write_text(
            rr.render_images(manifest, "assets/images/cg"), encoding="utf-8"
        )

    print(f"built {len(written)} scenes: {', '.join(written)}")
    print(f"characters: {', '.join(speakers)}")


if __name__ == "__main__":
    main()
