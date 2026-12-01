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
from collections import Counter, defaultdict
from pathlib import Path

PS2_MARKERS_RE = re.compile(r"\\(?:FS|FE|LC|RC|O|o|k|p|d|n|t\d+|\d{2})")

# Screen geometry.  The engine draws each 512x512 character frame as a sprite
# anchored at the bottom-centre of the 640x480 screen (setObjXY(x, 480)).  The
# frame is drawn at CHAR_SCALE; characters whose scripted positions are too
# close for their artwork are spread apart instead of overlapping.
SCREEN_W = 640
SCREEN_H = 480
CHAR_FRAME = 512
CHAR_SCALE = 0.9
# Most sprites have transparent margins; scale each one so the visible artwork
# fills the screen height instead of scaling the 512 px frame blindly.
CHAR_TARGET_HEIGHT = 470.0
CHAR_GAP = 6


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


def paginate_text(text: str, limit: int = 200) -> list[str]:
    """Split text on word boundaries into pages of at most ``limit`` chars."""
    if len(text) <= limit:
        return [text]
    pages: list[str] = []
    rest = text.strip()
    while len(rest) > limit:
        cut = rest.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        pages.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        pages.append(rest)
    return pages


def dialogue_pages(text: str, limit: int = 200) -> list[str]:
    """Page a ``Name: "line"`` record, keeping the name and quotes on each page."""
    prefix = ""
    body = text
    name = speaker_name(text)
    if name:
        prefix = name + ": "
        body = text.split(":", 1)[1].strip()
    quoted = len(body) >= 2 and body[0] == '"' and body[-1] == '"'
    inner = body[1:-1].strip() if quoted else body
    pages = paginate_text(inner, limit)
    if quoted:
        return [f'{prefix}"{page}"' for page in pages]
    return [prefix + page for page in pages]


def ensure_bboxes(manifest: dict[str, dict], base: Path) -> None:
    """Record each sprite's opaque bounding box, used by the layout pass.

    ``tools/sprite_compose.py`` writes the field for fresh builds; manifests
    from an earlier extraction predate it, so derive it from the PNGs when
    they are still around.
    """
    try:
        from PIL import Image
    except ImportError:  # Pillow is optional for rendering
        return
    for info in manifest.values():
        if info.get("bbox"):
            continue
        boxes = []
        for frame in info.get("frames", []):
            path = base / frame
            if not path.exists():
                continue
            with Image.open(path) as image:
                box = image.convert("RGBA").getchannel("A").getbbox()
            if box:
                boxes.append(box)
        if boxes:
            info["bbox"] = [
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes),
            ]


def layout_characters(
    char_state: dict[int, int],
    char_pos: dict[int, int],
    char_manifest: dict[str, dict] | None,
    char_widths: dict[int, float] | None = None,
) -> dict[int, tuple[float, float]]:
    """Place the visible characters side by side without overlapping.

    ``char_pos`` is the script's centre x for each character.  If two
    characters are too close for their artwork the group is spread apart,
    keeping its mean position, and the whole group is shrunk just enough to
    stay on screen if it still does not fit.  ``char_widths`` optionally fixes
    each character's width for the whole scene (the widest sprite it uses) so
    that changing expression does not resize the group.  Returns ``{char_id:
    (frame_left, zoom)}``; ``frame_left`` is the x of the scaled 512 px frame's
    left edge.
    """
    if not char_state:
        return {}

    widths = {}
    boxes = {}
    base_zoom = {}
    for cid, sprite in char_state.items():
        info = (char_manifest or {}).get(str(sprite)) or {}
        box = info.get("bbox")
        boxes[cid] = box or [0, 0, CHAR_FRAME, CHAR_FRAME]
        widths[cid] = (char_widths or {}).get(cid) or float(boxes[cid][2] - boxes[cid][0])
        content_height = float(boxes[cid][3] - boxes[cid][1])
        if box and content_height > 0:
            base_zoom[cid] = min(1.35, max(0.8, CHAR_TARGET_HEIGHT / content_height))
        else:
            base_zoom[cid] = CHAR_SCALE

    order = sorted(char_state, key=lambda c: (char_pos.get(c, 320), c))
    desired = [float(char_pos.get(c, 320)) for c in order]

    def solve(zooms: dict[int, float]) -> list[float] | None:
        half = [widths[c] * zooms[c] / 2 for c in order]
        centres = list(desired)
        for _ in range(200):
            moved = False
            for i in range(len(order) - 1):
                need = half[i] + half[i + 1] + CHAR_GAP
                gap = centres[i + 1] - centres[i]
                if gap < need - 0.01:
                    push = (need - gap) / 2
                    centres[i] -= push
                    centres[i + 1] += push
                    moved = True
            for i, centre in enumerate(centres):
                lo, hi = half[i], SCREEN_W - half[i]
                if centre < lo:
                    centres[i] = lo
                    moved = True
                elif centre > hi:
                    centres[i] = hi
                    moved = True
            if not moved:
                break
        spaced = all(
            centres[i + 1] - centres[i] >= half[i] + half[i + 1] + CHAR_GAP - 0.5
            for i in range(len(order) - 1)
        )
        inside = all(
            centres[i] - half[i] >= -0.5 and centres[i] + half[i] <= SCREEN_W + 0.5
            for i in range(len(order))
        )
        # With three or more characters the script's slots are simply too close
        # for full-size artwork; keep the scale and accept some overlap there
        # rather than shrinking everyone.
        return centres if inside and (spaced or len(order) > 2) else None

    zooms = {c: base_zoom[c] for c in order}
    centres = solve(zooms)
    if centres is None:
        # Shrink the whole group by one common factor until it fits.
        total = sum(widths[c] * zooms[c] for c in order)
        factor = (SCREEN_W - CHAR_GAP * (len(order) - 1)) / total * 0.999
        for c in order:
            zooms[c] *= factor
        centres = solve(zooms)
    if centres is None:  # extremely defensive fallback
        centres = [SCREEN_W / 2] * len(order)

    layout = {}
    for cid, centre in zip(order, centres):
        content_cx = (boxes[cid][0] + boxes[cid][2]) / 2
        layout[cid] = (centre - content_cx * zooms[cid], zooms[cid])
    return layout


def speaker_maps(scenes: list[dict]) -> tuple[dict[int, int], dict[str, int]]:
    """Learn which sprite belongs to which speaking character.

    ``op 0x0d`` (XA) carries the speaking character's id in ``operands[0]``
    (3 = Reu, 5 = Hitoe, 7 = Tae, ...).  A sprite is attributed to the speaker
    when it is on screen while that character talks, weighted towards shots
    with a single character (where the attribution is unambiguous).  Returns
    ``(sprite_id -> character_id, speaker_name -> character_id)``, keeping only
    clear majorities.
    """
    votes: dict[int, Counter] = defaultdict(Counter)
    names: dict[str, Counter] = defaultdict(Counter)
    for scene in scenes:
        shown: dict[int, int] = {}
        identity = None
        for node in scene.get("nodes", []):
            op = node.get("op")
            if op == 0x04:
                shown[node["char_id"]] = node.get("sprite")
            elif op == 0x05:
                shown.pop(node["char_id"], None)
            elif op in (0x02, 0x2E):
                shown.clear()
            elif op == 0x0D:
                ops = node.get("operands") or []
                identity = ops[0] if ops else None
            elif node.get("kind") == "text":
                text = tidy(strip_ps2_markers(node.get("text") or ""))
                name = speaker_name(text)
                if name and identity is not None:
                    names[name][identity] += 1
                    weight = 2 if len(shown) == 1 else 1
                    for sprite in shown.values():
                        votes[sprite][identity] += weight
                identity = None

    sprite_map = {}
    for sprite, counter in votes.items():
        identity, count = counter.most_common(1)[0]
        if count >= sum(counter.values()) * 0.55:
            sprite_map[sprite] = identity
    name_map = {}
    for name, counter in names.items():
        identity, count = counter.most_common(1)[0]
        if count >= sum(counter.values()) * 0.6:
            name_map[name] = identity
    return sprite_map, name_map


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
    sprite_identity: dict[int, int] | None = None,
    name_identity: dict[str, int] | None = None,
) -> str:
    manifest = cg_manifest or {}
    char_available = set((char_manifest or {}).keys())
    voice_available = set((voice_manifest or {}).keys())
    bgm_files = {int(k): v.get("file") for k, v in (bgm_manifest or {}).items()}
    used: dict[str, str] = {}
    nodes = scene.get("nodes", [])
    sprite_identity = sprite_identity or {}
    name_identity = name_identity or {}
    char_pos: dict[int, int] = {}
    char_state: dict[int, int] = {}
    char_layout: dict[int, tuple[int, int, int, int]] = {}
    char_z: dict[int, int] = {}
    front_char: int | None = None
    last_char_id = -1
    pending_voice: int | None = None
    pending_identity: int | None = None
    current_bgm: int | None = None
    nvl_mode = False
    nvl_page: list[str] = []
    nvl_page_active = False

    # Widest sprite each character uses in this scene, so the group does not
    # visibly resize when an expression changes.
    scene_widths: dict[int, float] = {}
    for node in nodes:
        if node.get("kind") != "command" or node.get("op") != 0x04:
            continue
        info = (char_manifest or {}).get(str(node.get("sprite"))) or {}
        box = info.get("bbox")
        if box:
            cid = node.get("char_id", -1)
            scene_widths[cid] = max(scene_widths.get(cid, 0.0), float(box[2] - box[0]))

    def emit_chars() -> None:
        """Show/move the visible characters, never letting them overlap."""
        layout = layout_characters(char_state, char_pos, char_manifest, scene_widths)
        for cid in sorted(char_state):
            if cid not in layout:
                continue
            sprite = char_state[cid]
            left, zoom = layout[cid]
            z = char_z.get(cid, 0)
            key = (sprite, round(left), round(zoom * 1000), z)
            if char_layout.get(cid) == key:
                continue
            lines.append(f'    show expression "char_{sprite:04d}_0" as char{cid} zorder {z}:')
            lines.append(f"        xpos {round(left)}")
            lines.append(f"        ypos {round(SCREEN_H - CHAR_FRAME * zoom)}")
            lines.append(f"        zoom {zoom:.4f}")
            char_layout[cid] = key

    def set_front(cid: int | None) -> None:
        """Raise the speaking character above the others."""
        nonlocal front_char
        if cid == front_char:
            return
        if front_char is not None:
            char_z[front_char] = 0
        front_char = cid if cid in char_state else None
        if front_char is not None:
            char_z[front_char] = 1
        emit_chars()

    # Which speaker each display slot currently represents, learned from the
    # sprites it has shown (some sprites are shared between characters, so the
    # whole slot is more reliable than a single image).  A short window lets a
    # slot change character later in the scene.
    slot_votes: dict[int, list[int]] = defaultdict(list)

    def note_sprite(cid: int, sprite: int) -> None:
        identity = sprite_identity.get(sprite)
        if identity is not None:
            slot_votes[cid].append(identity)
            del slot_votes[cid][:-8]

    def slot_identity(cid: int) -> int | None:
        votes = slot_votes.get(cid)
        if not votes:
            return None
        identity, count = Counter(votes).most_common(1)[0]
        return identity if count >= len(votes) * 0.6 else None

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
    lines.append("    $ nvl_active = False")
    lines.append("")

    pending_choices: list[tuple[int, str | None]] = []
    i = 0
    while i < len(nodes):
        node = nodes[i]

        if node["kind"] == "text":
            text = tidy(strip_ps2_markers(node.get("text") or ""))
            name = speaker_name(text) if text else None
            speaker = None
            if name is not None:
                identity = pending_identity
                if identity is None:
                    identity = name_identity.get(name)
                if identity is not None:
                    matches = [
                        cid for cid, sprite in char_state.items()
                        if sprite_identity.get(sprite) == identity
                    ]
                    if len(matches) != 1:
                        matches = [
                            cid for cid in char_state
                            if slot_identity(cid) == identity
                        ]
                    if len(matches) == 1:
                        speaker = matches[0]
            if speaker is not None:
                set_front(speaker)
            if pending_voice is not None:
                lines.append(f'    voice "assets/voice/v{pending_voice:05d}.ogg"')
                flap = speaker if speaker is not None else last_char_id
                if flap in char_state:
                    sprite = char_state[flap]
                    layout = layout_characters(char_state, char_pos, char_manifest, scene_widths)
                    left, zoom = layout[flap]
                    lines.append(f"    show expression mouth_flap({sprite}, {pending_voice}) as char{flap} zorder {char_z.get(flap, 0)}:")
                    lines.append(f"        xpos {round(left)}")
                    lines.append(f"        ypos {round(SCREEN_H - CHAR_FRAME * zoom)}")
                    lines.append(f"        zoom {zoom:.4f}")
                    char_layout[flap] = (sprite, round(left), round(zoom * 1000), char_z.get(flap, 0))
                pending_voice = None
            pending_identity = None
            if text:
                if nvl_mode:
                    if nvl_page_active:
                        nvl_page.append(text)
                    else:
                        lines.append(f'    nvl_narrator "{renpy_escape(text)}"')
                else:
                    # The original ADV box shows the speaker inline:
                    #   Hitoe: "First off, ..."
                    # and pages long text instead of growing the window.
                    for page in dialogue_pages(text):
                        lines.append(f'    narrator "{renpy_escape(page)}"')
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
                lines.append("    $ nvl_active = True")
                lines.append("    nvl clear")
                nvl_mode = True
            elif not hide and nvl_mode:
                if nvl_page_active:
                    flush_nvl_page()
                    nvl_page_active = False
                lines.append("    $ nvl_active = False")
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
            operands = node.get("operands") or []
            if operands:
                pending_identity = operands[0]
            i += 1
            continue

        if op == 0x3A:  # MoviePlay
            video_id = (node.get("operands") or [None])[0]
            if video_id in (0x240, 0x241):
                lines.append(f'    $ renpy.movie_cutscene("assets/video/title_{video_id:03x}.mpg")')
            else:
                lines.append(f"    # movie {video_id} not extracted")
            i += 1
            continue

        if op in (0x38, 0x3F):  # character position
            char_pos[node["char_id"]] = node["x_center"]
            if node["char_id"] in char_state:
                emit_chars()
            i += 1
            continue

        if op == 0x04:  # show / update character expression
            sprite = node.get("sprite")
            char_id = node.get("char_id", -1)
            if sprite is not None and str(sprite) in char_available:
                changing = char_id in char_state and char_state.get(char_id) != sprite
                last_char_id = char_id
                char_state[char_id] = sprite
                note_sprite(char_id, sprite)
                emit_chars()
                if changing:
                    lines.append("    with Dissolve(0.5)")
            else:
                lines.append(f"    # character sprite {sprite} not extracted")
            i += 1
            continue

        if op == 0x05:  # hide character
            char_id = node.get("char_id", -1)
            if char_state.pop(char_id, None) is not None:
                lines.append(f"    hide char{char_id}")
                char_layout.pop(char_id, None)
                char_z.pop(char_id, None)
                if front_char == char_id:
                    front_char = None
                emit_chars()
            i += 1
            continue

        if op == 0x40:
            lines.append(f"    # ChrDspw sprite {node.get('sprite')}")
            i += 1
            continue

        bg_id = node.get("bg_id")
        if bg_id is not None:
            entry = manifest.get(str(bg_id))
            if bg_id == 0:
                # CG id 0 means "no CG"; showing cg_000 (the logo on white)
                # would be wrong.
                lines.append("    scene black with fade")
            elif entry:
                stem = Path(entry["file"]).stem
                uv0 = node.get("uv0")
                uv1 = node.get("uv1")
                if (
                    node.get("op") == 0x2E
                    and uv0 and uv1
                    and len(uv0) == 2 and len(uv1) == 2
                    and uv1[0] > 0 and uv1[1] > 0
                    and tuple(uv1) != (640, 480)
                ):
                    # The script crops a sub-rectangle of the CG and stretches
                    # it to the screen: this is the CG zoom.
                    x, y = uv0
                    w, h = uv1
                    zoom = 640.0 / w
                    lines.append(
                        f'    scene expression Transform(Crop(({x}, {y}, {w}, {h}), "{stem}"), zoom={zoom:.4f}) with fade'
                    )
                else:
                    lines.append(f"    scene {stem} with fade")
            else:
                lines.append(f"    # background cg {bg_id} not extracted")
            # The engine frees the character images on every background/CG
            # change (oscrBGFade/oscrCgDsp clear sdChrImg), so drop them here
            # too; a later CharDisp command re-shows whoever is still present.
            for cid in sorted(char_state):
                lines.append(f"    hide char{cid}")
            char_state.clear()
            char_layout.clear()
            char_z.clear()
            front_char = None
            last_char_id = -1
            if bg_id:
                lines.append(f"    $ mark_cg_seen({bg_id})")
        elif op == 0x13:  # BgmPlay
            bgm_id = node.get("bgm_id")
            entry = (bgm_manifest or {}).get(str(bgm_id), {})
            filename = entry.get("file") or (bgm_files.get(bgm_id) if bgm_id is not None else None)
            intro = entry.get("intro")
            loop = entry.get("loop")
            if filename and bgm_id != current_bgm:
                if intro and loop:
                    lines.append(f'    play music "assets/bgm/{intro}" fadeout 0.5 fadein 0.5')
                    lines.append(f'    queue music "assets/bgm/{loop}" loop')
                else:
                    lines.append(f'    play music "assets/bgm/{filename}" loop fadeout 0.5 fadein 0.5')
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
        ensure_bboxes(char_manifest, args.char_manifest.parent)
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
