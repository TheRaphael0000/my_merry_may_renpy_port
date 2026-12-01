"""Render a decoded scene JSON IR as a Ren'Py label (core gameplay only).

Input is produced by ``tools/decode_scripts.py``.  Commands are walked in
script order so backgrounds, waits and dialogue stay interleaved.

Control flow is translated directly from the VM:

* ``op 0x08 <id>`` defines a label (``<scene>_L<id>``);
* ``op 0x0b`` / ``op 0x2c`` / ``op 0x6f`` become ``jump``;
* a ``SentakuWrite``* / ``SentakuDisp`` / ``SwitchCheck`` / ``SentakuDispatch``
  group becomes a Ren'Py ``menu`` whose items jump to the chosen label.

Background ids resolve through the manifest written by ``tools/cg_extract.py``.
Music is sequenced IECS, so BGM commands are emitted as comments.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

PS2_MARKERS_RE = re.compile(r"\\(?:FS|FE|LC|RC|O|o|k|p|d|n|t\d+|\d{2})")

# The engine draws each 512x512 character frame at half size (the object base is
# 256 px; its scissor matches the ~175x222 character) as an object anchored at
# the bottom-centre of the 640x480 screen: setObjXY(x, 480) with origin
# (-128, -256).  So the frame top is 480 - 256 = 224.
CHAR_FRAME = 512
CHAR_SCALE = 0.5
SCREEN_H = 480
CHAR_SIZE = int(CHAR_FRAME * CHAR_SCALE)      # 256 on screen
CHAR_Y = SCREEN_H - CHAR_SIZE                 # 224
CHAR_X = CHAR_SIZE // 2                       # 128


def strip_ps2_markers(text: str) -> str:
    # `\n` is a real line break; the whitelisted codes are renderer controls
    # (\FS/\FE font, \LC/\RC colour, \O outline, \k/\p wait/page, \tNN timing).
    text = text.replace("\\n", "\n")
    text = PS2_MARKERS_RE.sub("", text)
    text = text.strip("\x00")
    return text.strip()


def tidy(text: str) -> str:
    """Undo the original renderer's fixed-width padding and literal escapes."""
    text = text.replace("\\n", "\n")
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
    return text.strip()


def renpy_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def speaker_name(raw: str) -> str | None:
    if ":" not in raw:
        return None
    name, rest = raw.split(":", 1)
    name = name.strip()
    # Reject sentence-like prefixes such as `Ever since... rule between us: "..."`.
    if not name or len(name) > 24 or name.count(" ") > 1:
        return None
    if not re.fullmatch(r"[A-Za-z0-9 .?!'\-]+", name):
        return None
    if not rest.lstrip().startswith('"'):
        return None
    return name


def ident(name: str, used: dict[str, str]) -> str:
    safe = re.sub(r"[^0-9A-Za-z_]+", "_", name).strip("_").lower()
    if not safe:
        safe = "mystery"
    base = safe
    n = 2
    while safe in used and used[safe] != name:
        safe = f"{base}{n}"
        n += 1
    used[safe] = name
    return safe


def render(
    scene: dict,
    label: str,
    cg_manifest: dict[str, dict] | None,
    char_manifest: dict[str, dict] | None = None,
    voice_manifest: dict[str, dict] | None = None,
    bgm_manifest: dict[str, dict] | None = None,
) -> str:
    manifest = cg_manifest or {}
    char_available = set((char_manifest or {}).keys())
    voice_available = set((voice_manifest or {}).keys())
    bgm_files = {int(k): v.get("file") for k, v in (bgm_manifest or {}).items()}
    used: dict[str, str] = {}
    nodes = scene.get("nodes", [])
    char_pos: dict[int, int] = {}
    char_state: dict[int, int] = {}
    last_char_id = -1
    pending_voice: int | None = None
    current_bgm: int | None = None
    nvl_mode = False
    nvl_page: list[str] = []
    nvl_page_active = False

    def flush_nvl_page() -> None:
        """Emit the collected NVL page as one clear + one full-screen block.

        The original pauses 60 ms between the page's text records (``\\t60``);
        the ``{w=0.06}`` tag reproduces that stagger so a page is not shown all
        at once, while still taking a single click to turn the page.
        """
        nonlocal nvl_page
        page = "{w=0.06}\n".join(part for part in nvl_page if part)
        nvl_page = []
        if page:
            lines.append("    nvl clear")
            lines.append(f'    nvl_narrator "{renpy_escape(page)}"')
    defined_labels = {
        n["label_id"] for n in nodes if n["kind"] == "command" and n["op"] == 0x08
    }

    def L(label_id: int) -> str:
        return f"{label}_L{label_id}"

    lines: list[str] = []
    lines.append(f"# Generated from {scene.get('source', 'unknown')}")
    lines.append(f"# Scene: {scene.get('scene', label)}")
    lines.append(f"label {label}:")
    lines.append("    scene black")
    lines.append("")

    pending_choices: list[tuple[int, str | None]] = []
    i = 0
    while i < len(nodes):
        node = nodes[i]

        if node["kind"] == "text":
            if pending_voice is not None:
                lines.append(f'    voice "assets/voice/v{pending_voice:05d}.ogg"')
                if last_char_id in char_state:
                    sprite = char_state[last_char_id]
                    x = char_pos.get(last_char_id, 320) - CHAR_X
                    lines.append(f"    show expression mouth_flap({sprite}) as char{last_char_id}:")
                    lines.append(f"        xpos {x}")
                    lines.append(f"        ypos {CHAR_Y}")
                    lines.append(f"        zoom {CHAR_SCALE}")
                pending_voice = None
            text = tidy(strip_ps2_markers(node.get("text") or ""))
            if text:
                if nvl_mode:
                    if nvl_page_active:
                        nvl_page.append(text)
                    else:
                        lines.append(f'    nvl_narrator "{renpy_escape(text)}"')
                else:
                    name = speaker_name(text)
                    if name is None:
                        lines.append(f'    narrator "{renpy_escape(text)}"')
                    else:
                        body = text.split(":", 1)[1].strip()
                        if len(body) >= 2 and body[0] == '"' and body[-1] == '"':
                            body = body[1:-1].strip()
                        lines.append(f'    {ident(name, used)} "{renpy_escape(body)}"')
            i += 1
            continue

        op = node["op"]

        if op == 0x08:  # label definition
            lines.append("")
            lines.append(f"label {L(node['label_id'])}:")
            i += 1
            continue

        if op == 0x0A:  # HensuuSet: script variable update
            idx = node.get("var_index")
            val = node.get("var_value")
            vop = node.get("var_op")
            expr = f"gv.get({val & 0x7FFF}, 0)" if val & 0x8000 else str(val)
            if vop == 0:
                lines.append(f"    $ gv[{idx}] = {expr}")
            elif vop == 1:
                lines.append(f"    $ gv[{idx}] = gv.get({idx}, 0) + 1")
            elif vop == 2:
                lines.append(f"    $ gv[{idx}] = gv.get({idx}, 0) - 1")
            elif vop == 3:
                lines.append(f"    $ gv[{idx}] = gv.get({idx}, 0) + {expr}")
            else:
                lines.append(f"    # var {idx} op {vop} = {val}")
            i += 1
            continue

        if op == 0x32:  # Jnequ: if var != value, jump
            idx = node.get("var_index")
            val = node.get("var_value")
            target = node.get("label_target")
            expr = f"gv.get({val & 0x7FFF}, 0)" if val & 0x8000 else str(val)
            if target in defined_labels:
                lines.append(f"    if gv.get({idx}, 0) != {expr}:")
                lines.append(f"        jump {L(target)}")
            i += 1
            continue

        if op in (0x6E, 0x71):  # IfNotZero / IfZero
            idx = node.get("var_index")
            target = node.get("label_target")
            fallback = node.get("label_fallback")
            test = "!=" if op == 0x6E else "=="
            if target in defined_labels:
                lines.append(f"    if gv.get({idx}, 0) {test} 0:")
                lines.append(f"        jump {L(target)}")
            if fallback not in (-1, 0xFFFFFFFF) and fallback in defined_labels:
                lines.append(f"    jump {L(fallback)}")
            i += 1
            continue

        if op == 0x33:  # sdWndDisp: 0 hides the ADV window (NVL), 1 restores it
            hide = node["operands"][0] == 0
            if hide and not nvl_mode:
                lines.append("    nvl clear")
                nvl_mode = True
            elif not hide and nvl_mode:
                if nvl_page_active:
                    flush_nvl_page()
                    nvl_page_active = False
                lines.append("    nvl clear")
                nvl_mode = False
            i += 1
            continue

        if op == 0x5D:  # text page begin (3) / end (4) markers
            value = node["operands"][0] if node.get("operands") else None
            if nvl_mode and value == 3:
                if nvl_page_active:
                    flush_nvl_page()
                nvl_page_active = True
            elif nvl_mode and value == 4 and nvl_page_active:
                flush_nvl_page()
                nvl_page_active = False
            i += 1
            continue

        if op == 0x00:  # choice text
            pending_choices.append((node.get("choice_slot") or len(pending_choices) + 1, node.get("choice_text")))
            i += 1
            continue

        if op == 0x01:  # choice menu
            targets: dict[int, int] = {}
            j = i + 1
            while j < len(nodes) and nodes[j]["kind"] == "command" and nodes[j]["op"] in (0x36, 0x6F):
                if nodes[j]["op"] == 0x6F:
                    targets[nodes[j]["branch_slot"]] = nodes[j]["label_target"]
                j += 1
            lines.append("    menu:")
            for slot, choice in pending_choices:
                text = tidy(strip_ps2_markers(choice or f"Choice {slot}"))
                target = targets.get(slot - 1)
                lines.append(f'        "{renpy_escape(text)}":')
                if target is not None and target in defined_labels:
                    lines.append(f"            jump {L(target)}")
                elif target is not None:
                    lines.append(f"            # cross-block target label {target} (unresolved)")
                    lines.append("            return")
                else:
                    lines.append("            pass")
            pending_choices = []
            i = j
            continue

        if op in (0x36, 0x6F):  # consumed by the menu above
            i += 1
            continue

        if op in (0x0B, 0x2C):  # unconditional goto
            target = node["label_target"]
            if target in defined_labels:
                lines.append(f"    jump {L(target)}")
            else:
                lines.append(f"    # cross-block goto label {target} (unresolved)")
                lines.append("    return")
            i += 1
            continue

        if op == 0x0D:  # voice + text
            vid = node.get("voice_id")
            if vid is not None and str(vid) in voice_available:
                pending_voice = vid
            i += 1
            continue

        if op in (0x38, 0x3F):  # character position
            char_pos[node["char_id"]] = node["x_center"]
            i += 1
            continue

        if op == 0x04:  # show / update character expression
            sprite = node.get("sprite")
            char_id = node.get("char_id", -1)
            if sprite is not None and str(sprite) in char_available:
                last_char_id = char_id
                if char_state.get(char_id) != sprite:
                    x = char_pos.get(char_id, 320) - CHAR_X
                    lines.append(f'    show expression "char_{sprite:04d}_0" as char{char_id}:')
                    lines.append(f"        xpos {x}")
                    lines.append(f"        ypos {CHAR_Y}")
                    lines.append(f"        zoom {CHAR_SCALE}")
                    char_state[char_id] = sprite
            else:
                lines.append(f"    # character sprite {sprite} not extracted")
            i += 1
            continue

        if op == 0x05:  # hide character
            char_id = node.get("char_id", -1)
            if char_state.pop(char_id, None) is not None:
                lines.append(f"    hide char{char_id}")
            i += 1
            continue

        if op == 0x40:
            lines.append(f"    # ChrDspw sprite {node.get('sprite')}")
            i += 1
            continue

        bg_id = node.get("bg_id")
        if bg_id is not None:
            entry = manifest.get(str(bg_id))
            if entry:
                lines.append(f"    scene {Path(entry['file']).stem} with fade")
            else:
                lines.append(f"    # background cg {bg_id} not extracted")
            # The engine frees the character images on every background/CG
            # change (oscrBGFade/oscrCgDsp clear sdChrImg), so drop them here
            # too; a later CharDisp command re-shows whoever is still present.
            for cid in sorted(char_state):
                lines.append(f"    hide char{cid}")
            char_state.clear()
            last_char_id = -1
            lines.append(f"    $ mark_cg_seen({bg_id})")
        elif op == 0x13:  # BgmPlay
            bgm_id = node.get("bgm_id")
            filename = bgm_files.get(bgm_id) if bgm_id is not None else None
            if filename and bgm_id != current_bgm:
                lines.append(f'    play music "assets/bgm/{filename}" fadeout 0.5 fadein 0.5')
                current_bgm = bgm_id
            elif not filename:
                lines.append(f"    # bgm {bgm_id} not rendered")
        elif op == 0x14:  # BgmStop
            if current_bgm is not None:
                lines.append("    stop music fadeout 0.5")
                current_bgm = None
        elif op == 0x3B and node.get("wait_frames"):
            lines.append(f"    pause {node['wait_frames'] / 60.0:.2f}")
        elif op == 0x06:
            target = node.get("target_label")
            if target:
                lines.append(f"    jump {target}")
            else:
                lines.append(
                    f"    # set script prog={node['operands'][0]} addr=0x{node['operands'][1]:08x}"
                )
                lines.append("    return")
        elif op == 0x61:  # end of script
            lines.append("    return")
        i += 1

    if nvl_page_active:
        flush_nvl_page()
        nvl_page_active = False

    lines.append("")
    lines.append("    return")
    lines.append("")
    return "\n".join(lines)


def render_characters(scene: dict) -> str:
    used: dict[str, str] = {}
    speakers: list[str] = []
    for node in scene.get("nodes", []):
        if node["kind"] != "text":
            continue
        text = tidy(strip_ps2_markers(node.get("text") or ""))
        name = speaker_name(text)
        if name and name not in speakers:
            speakers.append(name)
    lines = ["# Generated character definitions.", "define narrator = Character(None)", ""]
    for name in speakers:
        safe = ident(name, used)
        if safe == "narrator":
            continue
        lines.append(f'define {safe} = Character({json.dumps(name, ensure_ascii=False)})')
    lines.append("")
    return "\n".join(lines)


def render_images(
    cg_manifest: dict[str, dict],
    cg_subdir: str,
    char_manifest: dict[str, dict] | None = None,
    char_subdir: str = "assets/images/characters",
) -> str:
    lines = ["# Generated image definitions (assets are not committed).", ""]
    for cg_id in sorted(cg_manifest, key=lambda k: int(k)):
        entry = cg_manifest[cg_id]
        stem = Path(entry["file"]).stem
        rel = f"{cg_subdir}/{entry['file']}".replace("\\", "/")
        lines.append(f'image {stem} = "{rel}"')
    if char_manifest:
        for idx in sorted(char_manifest, key=lambda k: int(k)):
            for frame in char_manifest[idx]["frames"]:
                stem = Path(frame).stem
                rel = f"{char_subdir}/{frame}".replace("\\", "/")
                lines.append(f'image {stem} = "{rel}"')
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", type=Path, required=True, help="scene JSON IR")
    parser.add_argument("--label", required=True, help="Ren'Py label name")
    parser.add_argument("--out", type=Path, required=True, help="output .rpy path")
    parser.add_argument("--characters-out", type=Path, help="optional characters .rpy path")
    parser.add_argument("--cg-manifest", type=Path, help="manifest from tools/cg_extract.py")
    parser.add_argument("--char-manifest", type=Path, help="manifest from tools/sprite_compose.py")
    parser.add_argument("--voice-manifest", type=Path, help="manifest from tools/voice_extract.py")
    parser.add_argument("--bgm-manifest", type=Path, help="manifest from tools/render_bgm.py")
    parser.add_argument("--images-out", type=Path, help="optional images .rpy path")
    parser.add_argument("--cg-subdir", default="assets/images/cg", help="image path prefix in game/")
    parser.add_argument("--char-subdir", default="assets/images/characters", help="character path prefix in game/")
    args = parser.parse_args()

    scene = json.loads(args.scene.read_text(encoding="utf-8"))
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

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        render(scene, args.label, manifest, char_manifest, voice_manifest, bgm_manifest),
        encoding="utf-8",
    )
    if args.characters_out:
        args.characters_out.parent.mkdir(parents=True, exist_ok=True)
        args.characters_out.write_text(render_characters(scene), encoding="utf-8")
    if args.images_out and manifest is not None:
        args.images_out.parent.mkdir(parents=True, exist_ok=True)
        args.images_out.write_text(
            render_images(manifest, args.cg_subdir, char_manifest, args.char_subdir),
            encoding="utf-8",
        )
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
