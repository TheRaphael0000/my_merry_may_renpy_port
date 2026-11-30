"""Render a decoded scene JSON IR as a minimal Ren'Py `.rpy` label.

Input is produced by tools/decode_scripts.py. This is intentionally a thin
mapper for the vertical slice; full opcode semantics remain in the JSON IR.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

PS2_MARKERS_RE = re.compile(r"\\k\\p|\\k|\\p")


def strip_ps2_markers(text: str) -> str:
    text = PS2_MARKERS_RE.sub("", text)
    # The original renderer pads lines to fixed-width slots; trim harmless padding.
    text = text.strip("\x00")
    text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
    return text.strip()


def renpy_escape(text: str) -> str:
    # Convert original `\n` literal escapes to actual line breaks; escape Ren'Py.
    text = text.replace("\\n", "\n")
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    return text


def speaker_name(raw: str) -> str | None:
    if ":" not in raw:
        return None
    name, rest = raw.split(":", 1)
    name = name.strip()
    # PS2 dialogue uses `Speaker: "..."`. Narration can contain colons; only
    # treat this as a speaker when the remainder starts with a quoted body.
    if not name or not rest.lstrip().startswith('"'):
        return None
    return name


def ident(name: str) -> str:
    safe = re.sub(r"[^0-9A-Za-z_]+", "_", name).strip("_").lower()
    return safe or "unknown"


def render(scene: dict, label: str) -> str:
    lines: list[str] = []
    lines.append(f"# Generated from {scene.get('source', 'unknown')}")
    lines.append(f"# Scene: {scene.get('scene', label)}")
    lines.append(f"label {label}:")
    lines.append("    scene black")
    lines.append("")

    speakers: dict[str, str] = {}
    outputs: list[tuple[str | None, str]] = []

    for item in scene.get("text", []):
        text = strip_ps2_markers(item)
        if not text:
            continue
        name = speaker_name(text)
        body = text
        if name is not None:
            # Remove `Speaker:` prefix; keep original speaker display name.
            body = text.split(":", 1)[1].strip()
            # Remove matching outer quotes around the dialogue body if present.
            if len(body) >= 2 and body[0] == '"' and body[-1] == '"':
                body = body[1:-1].strip()
            speakers.setdefault(name, ident(name))
        outputs.append((name, body))

    for name, display in sorted(speakers.items()):
        safe = ident(name)
        if safe == "narrator":
            continue
        # Generated character definitions are emitted at top level below; here we
        # only collect names. Ren'Py `Character` definitions are rendered in
        # `render_characters`.
        pass

    for name, body in outputs:
        if not body:
            continue
        if name is None:
            lines.append(f'    narrator "{renpy_escape(body)}"')
        else:
            lines.append(f'    {ident(name)} "{renpy_escape(body)}"')
    lines.append("")
    lines.append("    return")
    lines.append("")
    return "\n".join(lines)


def render_characters(scene: dict) -> str:
    speakers: set[str] = set()
    for item in scene.get("text", []):
        text = strip_ps2_markers(item)
        name = speaker_name(text)
        if name:
            speakers.add(name)
    lines = ["# Generated character definitions.", "define narrator = Narrator(who=\"\")", ""]
    for name in sorted(speakers):
        safe = ident(name)
        if safe == "narrator":
            continue
        lines.append(f'define {safe} = Character({json.dumps(name, ensure_ascii=False)})')
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", type=Path, required=True, help="scene JSON IR")
    parser.add_argument("--label", required=True, help="Ren'Py label name")
    parser.add_argument("--out", type=Path, required=True, help="output .rpy path")
    parser.add_argument("--characters-out", type=Path, help="optional output characters .rpy path")
    args = parser.parse_args()

    scene = json.loads(args.scene.read_text(encoding="utf-8"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(scene, args.label), encoding="utf-8")
    if args.characters_out:
        args.characters_out.parent.mkdir(parents=True, exist_ok=True)
        args.characters_out.write_text(render_characters(scene), encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
