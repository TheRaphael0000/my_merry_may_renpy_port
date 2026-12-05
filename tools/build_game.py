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
import unicodedata
from pathlib import Path

from elf import ELF32
import decode_scripts as ds
import render_renpy as rr

MEMORIES_SADR = 0x2D44D0
PROGRAM_BLOCKS = 18
PROGRAM_COUNT = 8


def program_prefix(program: int) -> str:
    """Scene-label prefix for a programme (matches build.py's convention)."""
    return "o0p" if program == 0 else "p"


def scene_label(program: int, block: int) -> str:
    return f"{program_prefix(program)}{program}b{block:02d}"


def load_all_blocks(elf: ELF32) -> list[list[int]]:
    """``memories_sadr`` is 8 programmes x 18 block addresses."""
    table = struct.unpack("<144I", elf.read_vaddr(MEMORIES_SADR, 144 * 4))
    return [list(table[p * PROGRAM_BLOCKS:(p + 1) * PROGRAM_BLOCKS]) for p in range(PROGRAM_COUNT)]


def resolve_script(all_blocks: list[list[int]], program: int, address: int) -> tuple[int, int] | None:
    """Map a ``SetScript`` target address to ``(programme, block)``."""
    if not 0 <= program < len(all_blocks):
        return None
    blocks = all_blocks[program]
    if address in blocks:
        return program, blocks.index(address)
    for i, start in enumerate(blocks):
        if not start:
            continue
        end = blocks[i + 1] if i + 1 < PROGRAM_BLOCKS and blocks[i + 1] else start + 0x10000
        if start <= address < end:
            return program, i
    return None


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
    return load_all_blocks(elf)[program]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--elf", type=Path, required=True)
    parser.add_argument("--cg-manifest", type=Path)
    parser.add_argument("--char-manifest", type=Path)
    parser.add_argument("--voice-manifest", type=Path)
    parser.add_argument("--bgm-manifest", type=Path)
    parser.add_argument("--se-manifest", type=Path)
    parser.add_argument("--program", type=int, default=1)
    parser.add_argument("--blocks", default="0", help="e.g. 0-17 or 0,3,5")
    parser.add_argument("--game", type=Path, default=Path("game"))
    parser.add_argument("--scene-prefix", default="p")
    parser.add_argument("--scenes-dir", type=Path, default=Path("work/scenes"))
    parser.add_argument("--decode-only", action="store_true", help="write work/scenes JSON only")
    args = parser.parse_args()

    elf = ELF32(args.elf)
    all_blocks = load_all_blocks(elf)
    blocks = all_blocks[args.program]
    data = args.overlay.read_bytes()
    manifest = None
    if args.cg_manifest and args.cg_manifest.exists():
        manifest = json.loads(args.cg_manifest.read_text(encoding="utf-8"))
    char_manifest = None
    if args.char_manifest and args.char_manifest.exists():
        char_manifest = json.loads(args.char_manifest.read_text(encoding="utf-8"))
    voice_manifest = None
    if args.voice_manifest and args.voice_manifest.exists():
        voice_manifest = json.loads(args.voice_manifest.read_text(encoding="utf-8"))
    bgm_manifest = None
    if args.bgm_manifest and args.bgm_manifest.exists():
        bgm_manifest = json.loads(args.bgm_manifest.read_text(encoding="utf-8"))
    se_manifest = None
    if args.se_manifest and args.se_manifest.exists():
        se_manifest = json.loads(args.se_manifest.read_text(encoding="utf-8"))

    script_dir = args.game / "script"
    script_dir.mkdir(parents=True, exist_ok=True)
    scenes_dir = args.scenes_dir
    scenes_dir.mkdir(parents=True, exist_ok=True)

    # Learn which sprite belongs to which speaking character from every decoded
    # scene (the decode pass writes them all before the render pass runs).
    sprite_identity = name_identity = None
    if not args.decode_only:
        scene_irs = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(scenes_dir.glob("*.json"))
        ]
        sprite_identity, name_identity = rr.speaker_maps(scene_irs)

    speakers: list[str] = []
    written: list[str] = []
    for b in parse_blocks(args.blocks):
        va = blocks[b]
        if not va:
            continue
        nxt = (blocks[b + 1] if b + 1 < PROGRAM_BLOCKS and blocks[b + 1] else va + 0x10000)
        scene_name = f"{args.scene_prefix}{args.program}b{b:02d}"
        ir = ds.decode_overlay(
            data=data,
            start=va - ds.OVERLAY_BASE,
            end=nxt - ds.OVERLAY_BASE,
            scene=scene_name,
            source=str(args.overlay),
            elf=elf,
        )
        (scenes_dir / f"{scene_name}.json").write_text(
            json.dumps(ir, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        # Resolve SetScript targets through the full 8-programme block map, so
        # jumps between overlays (e.g. O0 -> O1) reach the right scene label.
        for node in ir["nodes"]:
            if node["kind"] == "command" and node["op"] == 0x06:
                program, address = node["operands"][0], node["operands"][1]
                target = resolve_script(all_blocks, program, address)
                if target:
                    node["target_label"] = scene_label(*target)
        out = script_dir / f"sc_{scene_name}.rpy"
        if not args.decode_only:
            out.write_text(
                rr.render(
                    ir,
                    scene_name,
                    manifest,
                    char_manifest,
                    voice_manifest,
                    bgm_manifest,
                    sprite_identity,
                    name_identity,
                    se_manifest=se_manifest,
                ),
                encoding="utf-8",
            )
        written.append(scene_name)

    if args.decode_only:
        print(f"decoded {len(written)} scenes to work/scenes")
        return

    # Merge speakers from *every* decoded scene so multi-overlay builds keep
    # characters defined only by another overlay. Also build the chapter index.
    chapters: list[tuple[str, str]] = []
    for path in sorted(scenes_dir.glob("*.json")):
        ir2 = json.loads(path.read_text(encoding="utf-8"))
        first_text = ""
        for node in ir2.get("nodes", []):
            if node["kind"] != "text":
                continue
            text = rr.tidy(rr.strip_ps2_markers(node.get("text") or ""))
            if not first_text and text:
                first_text = text
            name = rr.speaker_name(text)
            if name and name not in speakers:
                speakers.append(name)
        chapters.append((path.stem, first_text.replace('"', "'")[:50]))

    # Chapter index used by the main-menu chapter select (testing aid).
    chapter_lines = [
        "# Generated chapter index for the main-menu chapter select.",
        "define CHAPTERS = [",
    ]
    for scene_name, title in chapters:
        chapter_lines.append(f"    ({scene_name!r}, {title!r}),")
    chapter_lines.append("]")
    chapter_lines.append("")
    (script_dir / "chapters.rpy").write_text("\n".join(chapter_lines), encoding="utf-8")

    # Event-CG ids from the game's cgf3m table (its own CG gallery).
    cg_sym = next((s for s in elf.symbols() if s.name == "cgf3m"), None)
    cg_ids: list[int] = []
    if cg_sym and cg_sym.size:
        raw = elf.read_vaddr(cg_sym.value, cg_sym.size)
        cg_ids = sorted({int.from_bytes(raw[i : i + 2], "little") for i in range(0, len(raw), 2)})
    (script_dir / "gallery.rpy").write_text(
        "# Generated: event-CG ids from cgf3m (the game's CG gallery).\n"
        "define CG_IDS = %r\n" % cg_ids,
        encoding="utf-8",
    )

    # BGM gallery names (the game's music-room table at 0x2fba60) and the
    # rendered files, so the port can offer a music player / pick a menu theme.
    bgm_names: dict[int, str] = {}
    try:
        raw_names = elf.read_vaddr(0x2FBA60, 12 * 40)
        for i in range(40):
            ident, ptr, _length = struct.unpack_from("<III", raw_names, i * 12)
            if not ptr:
                continue
            try:
                text = elf.read_vaddr(ptr, 96).split(b"\x00")[0]
                text = text.decode("cp932")
            except (KeyError, UnicodeDecodeError):
                continue
            name = unicodedata.normalize("NFKC", text).strip()
            # The gallery ids are the leading track numbers.  The last entry
            # (the OP, "31. BUG?") stores 0x20000 in the id field, so trust
            # the title instead of the field.
            match = re.match(r"\s*(\d+)\.", name)
            if not match:
                continue
            ident = int(match.group(1))
            if ident < 1 or ident > 100:
                continue
            bgm_names[ident] = re.sub(r"^(\d+)\.\s*", r"\1. ", name)
    except KeyError:
        pass
    bgm_files = {int(k): v.get("file", "") for k, v in (bgm_manifest or {}).items()}
    # The OP ("BUG?") and ED ("?????") are CD-XA streams (A982/A983), not IECS
    # tracks; build.py extracts them next to the rendered BGM.
    bgm_files[31] = "op_bug.ogg"
    bgm_files[32] = "ed_song.ogg"
    bgm_names.setdefault(32, "32. Ending theme")
    (script_dir / "bgm.rpy").write_text(
        "# Generated: BGM gallery names and rendered files.\n"
        "define BGM_NAMES = %r\n"
        "define BGM_FILES = %r\n" % (dict(sorted(bgm_names.items())), dict(sorted(bgm_files.items()))),
        encoding="utf-8",
    )

    # merged character definitions
    used: dict[str, str] = {}
    lines = [
        "# Generated character definitions.",
        "define narrator = Character(None" + rr.CHARACTER_CTC + ")",
        "",
    ]
    for name in speakers:
        safe = rr.ident(name, used)
        if safe == "narrator":
            continue
        lines.append(
            f'define {safe} = Character({json.dumps(name, ensure_ascii=False)}{rr.CHARACTER_CTC})'
        )
    lines.append("")
    (script_dir / "characters.rpy").write_text("\n".join(lines), encoding="utf-8")

    if manifest is not None:
        (script_dir / "images.rpy").write_text(
            rr.render_images(manifest, "assets/images/cg", char_manifest), encoding="utf-8"
        )

    if not args.decode_only:
        voice_rpy = '''# Generated: mouth flap driven by the voice channel and LOC_RSYNC_R00.

init python:
    import json

    try:
        with renpy.open_file("assets/voice/voice_sync.json") as _fh:
            VOICE_SYNC = json.loads(_fh.read().decode("utf-8"))
    except Exception:
        VOICE_SYNC = {}

    SYNC_RATE = 60.0

    class MouthFlap(object):
        def __init__(self, sprite, sync=None):
            self.sprite = sprite
            self.sync = sync or ()
            self.threshold = (max(self.sync) * 0.12) if self.sync else 0

        def __call__(self, st, at):
            frame = 0
            if self.sync:
                pos = renpy.music.get_pos("voice")
                if pos is not None:
                    index = int(pos * SYNC_RATE)
                    if 0 <= index < len(self.sync) and self.sync[index] > self.threshold:
                        frame = 1
            else:
                frame = 1 if (renpy.sound.is_playing("voice") and int(st * 12) % 2) else 0
            path = "assets/images/characters/char_%04d_%d.png" % (self.sprite, frame)
            return Image(path), st + 0.016

    def mouth_flap(sprite, voice_id=None):
        sync = VOICE_SYNC.get(str(voice_id)) if voice_id is not None else None
        return DynamicDisplayable(MouthFlap(sprite, sync))
'''
        (script_dir / "voice.rpy").write_text(voice_rpy, encoding="utf-8")

    print(f"built {len(written)} scenes: {', '.join(written)}")
    print(f"characters: {', '.join(speakers)}")


if __name__ == "__main__":
    main()
