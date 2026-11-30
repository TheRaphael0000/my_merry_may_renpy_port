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

PS2_MARKERS_RE = re.compile(r"\\k\\p|\\k|\\p")


def strip_ps2_markers(text: str) -> str:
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
    if not name or len(name) > 24 or name.count(" ") > 2:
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


def render(scene: dict, label: str, cg_manifest: dict[str, dict] | None) -> str:
    manifest = cg_manifest or {}
    used: dict[str, str] = {}
    nodes = scene.get("nodes", [])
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
            text = tidy(strip_ps2_markers(node.get("text") or ""))
            if text:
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

        bg_id = node.get("bg_id")
        if bg_id is not None:
            entry = manifest.get(str(bg_id))
            if entry:
                lines.append(f"    scene {Path(entry['file']).stem} with fade")
            else:
                lines.append(f"    # background cg {bg_id} not extracted")
        elif op == 0x13:
            lines.append(f"    # bgm {node.get('bgm_id')} (IECS, not rendered yet)")
        elif op == 0x3B and node.get("wait_frames"):
            lines.append(f"    pause {node['wait_frames'] / 60.0:.2f}")
        elif op == 0x06:
            lines.append(f"    # set script prog={node['operands'][0]} addr=0x{node['operands'][1]:08x}")
            lines.append("    return")
        elif op == 0x61:  # end of script
            lines.append("    return")
        i += 1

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


def render_images(cg_manifest: dict[str, dict], cg_subdir: str) -> str:
    lines = ["# Generated image definitions (assets are not committed).", ""]
    for cg_id in sorted(cg_manifest, key=lambda k: int(k)):
        entry = cg_manifest[cg_id]
        stem = Path(entry["file"]).stem
        rel = f"{cg_subdir}/{entry['file']}".replace("\\", "/")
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
    parser.add_argument("--images-out", type=Path, help="optional images .rpy path")
    parser.add_argument("--cg-subdir", default="assets/images/cg", help="image path prefix in game/")
    args = parser.parse_args()

    scene = json.loads(args.scene.read_text(encoding="utf-8"))
    manifest = None
    if args.cg_manifest and args.cg_manifest.exists():
        manifest = json.loads(args.cg_manifest.read_text(encoding="utf-8"))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(scene, args.label, manifest), encoding="utf-8")
    if args.characters_out:
        args.characters_out.parent.mkdir(parents=True, exist_ok=True)
        args.characters_out.write_text(render_characters(scene), encoding="utf-8")
    if args.images_out and manifest is not None:
        args.images_out.parent.mkdir(parents=True, exist_ok=True)
        args.images_out.write_text(render_images(manifest, args.cg_subdir), encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
