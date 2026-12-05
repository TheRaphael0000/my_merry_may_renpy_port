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

# Appended to every ADV Character definition: the bobbing click-to-continue
# cursor (defined in game/screens.rpy) sits right after the final character.
CHARACTER_CTC = ', ctc=adv_cursor_ctc, ctc_position="nestled-close"'

# Screen geometry.  The engine draws each 512x512 character frame with its
# bottom-centre at (script x, 480): setObjXY(object, x, 480), scale 1.0.  The
# frame is not re-scaled to its opaque content and characters are not spread
# apart -- the script positions them, and overlap/priority is the script's job.
SCREEN_W = 640
SCREEN_H = 480
CHAR_FRAME = 512
CHAR_SCALE = 1.0


def s16(value: int) -> int:
    """Signed 16-bit value, as the script VM stores it in ``ogame_dat``."""
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def strip_ps2_markers(text: str) -> str:
    # `\n` is a real line break; the whitelisted codes are renderer controls
    # (\FS/\FE font, \LC/\RC colour, \O outline, \k/\p wait/page, \tNN timing).
    text = text.replace("\\n", "\n")
    text = PS2_MARKERS_RE.sub("", text)
    text = text.strip("\x00")
    return text.strip()


def strip_ps2_markers_keep_space(text: str) -> str:
    """Like ``strip_ps2_markers`` but keeps leading/trailing spaces.

    Consecutive text records in one page are appended verbatim, so the leading
    space of a continuation (e.g. ``" -ness."``) must survive until the page
    is assembled.
    """
    text = text.replace("\\n", "\n")
    text = PS2_MARKERS_RE.sub("", text)
    return text.strip("\x00")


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


def layout_characters(
    char_state: dict[int, int],
    char_pos: dict[int, int],
    char_scale: dict[int, float] | None = None,
) -> dict[int, tuple[float, float]]:
    """Place each frame exactly as the PS2 engine does.

    The 512x512 frame is anchored bottom-centre at the scripted x (``setObjXY``
    with y = 480), so the frame left edge is ``x - 512 * scale / 2`` and the
    scale is ``1.0`` unless ``ChrSclAuto`` changed it.  Returns ``{char_id:
    (frame_left, zoom)}``.
    """
    scales = char_scale or {}
    return {
        cid: (
            char_pos.get(cid, SCREEN_W / 2) - CHAR_FRAME * scales.get(cid, CHAR_SCALE) / 2,
            scales.get(cid, CHAR_SCALE),
        )
        for cid in char_state
    }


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
    se_manifest: dict[str, dict] | None = None,
) -> str:
    manifest = cg_manifest or {}
    char_available = set((char_manifest or {}).keys())
    voice_available = set((voice_manifest or {}).keys())
    bgm_files = {int(k): v.get("file") for k, v in (bgm_manifest or {}).items()}
    se_available = set((se_manifest or {}).keys())
    used: dict[str, str] = {}
    nodes = scene.get("nodes", [])
    sprite_identity = sprite_identity or {}
    name_identity = name_identity or {}
    char_pos: dict[int, int] = {}
    char_state: dict[int, int] = {}
    char_layout: dict[int, tuple[int, float, float, float, int, float]] = {}
    char_z: dict[int, int] = {}
    char_scale: dict[int, float] = {}
    char_y: dict[int, int] = {}
    char_alpha: dict[int, float] = {}
    front_char: int | None = None
    # ChrPri sets the scripted draw order.  Once it has, it is authoritative:
    # the original does not move characters to the front just because they are
    # talking (the script orders each shot itself), so the old speaker-front
    # heuristic is only a fallback for scenes that never issue ChrPri.
    pri_active = False
    last_char_id = -1
    pending_voice: int | None = None
    pending_voices: list[int] = []
    pending_text = ""
    pending_identity: int | None = None
    current_bgm: int | None = None
    nvl_mode = False
    nvl_page: list[str] = []
    nvl_page_active = False
    # Camera state for the current background/CG: the source rectangle
    # (x, y, width, height) that fills the screen.
    bg_stem: str | None = None
    bg_rect: tuple[int, int, int, int] = (0, 0, SCREEN_W, SCREEN_H)
    bg_saved_rect: tuple[int, int, int, int] | None = None
    last_camera: tuple[str, tuple[int, int, int, int]] | None = None
    fade_shown = False
    fade_out_active = False
    filter_shown = False

    def emit_camera(rect: tuple[int, int, int, int], duration: float) -> bool:
        """Animate the current background's source rectangle to ``rect``."""
        nonlocal last_camera
        if not bg_stem or rect == bg_rect or last_camera == (bg_stem, rect):
            return False
        ox, oy, ow, oh = bg_rect
        nx, ny, nw, nh = rect
        oz = SCREEN_W / max(1, ow)
        nz = SCREEN_W / max(1, nw)
        # Uniform zoom of the whole image, anchored top-left, so every frame
        # covers the screen while the camera pans/zooms.
        lines.append(f"    show {bg_stem} as bgbak zorder -1")
        lines.append(f"    show {bg_stem} as bg:")
        lines.append("        xanchor 0.0")
        lines.append("        yanchor 0.0")
        lines.append(f"        zoom {oz:.4f}")
        lines.append(f"        xpos {round(-ox * oz)}")
        lines.append(f"        ypos {round(-oy * oz)}")
        lines.append(
            f"        linear {duration:.2f} zoom {nz:.4f} "
            f"xpos {round(-nx * nz)} ypos {round(-ny * nz)}"
        )
        last_camera = (bg_stem, rect)
        return True

    def background_statement(
        stem: str,
        rect: tuple[int, int, int, int],
        transition: str | None,
    ) -> None:
        x, y, w, h = rect
        if (x, y, w, h) == (0, 0, SCREEN_W, SCREEN_H):
            stmt = f"    scene {stem} as bg"
        else:
            zx = SCREEN_W / max(1, w)
            zy = SCREEN_H / max(1, h)
            stmt = (
                f'    scene expression Transform(Crop(({x}, {y}, {w}, {h}), "{stem}"), '
                f"xzoom={zx:.4f}, yzoom={zy:.4f}) as bg"
            )
        if transition and not fade_out_active:
            stmt += f" with {transition}"
        lines.append(stmt)

    def char_image(cid: int, sprite: int) -> str:
        """The sprite displayable, dimmed when ChrCol selected a lower alpha."""
        base = f'"char_{sprite:04d}_0"'
        alpha = char_alpha.get(cid, 1.0)
        if alpha >= 0.999:
            return base
        return f'Transform({base}, alpha={alpha:.3f})'

    def emit_char(cid: int, sprite: int, left: float, zoom: float, z: int, animate: float | None) -> None:
        """Show one character, sliding/scaling from its previous layout."""
        bottom = float(char_y.get(cid, SCREEN_H))
        alpha = float(char_alpha.get(cid, 1.0))
        old = char_layout.get(cid)
        new_key = (sprite, float(left), float(zoom), bottom, z, alpha)
        if old is not None and old[0] == sprite:
            same_pos = (
                abs(old[1] - left) < 0.5
                and abs(old[2] - zoom) < 0.001
                and abs(old[3] - bottom) < 0.5
                and abs(old[5] - alpha) < 0.001
            )
            if same_pos:
                if old[4] != z:
                    # Same sprite/position, different zorder: re-show at the
                    # current layout so the next frame keeps the character in
                    # place instead of falling back to the default transform.
                    lines.append(
                        f'    show expression {char_image(cid, sprite)} as char{cid} '
                        f"zorder {z}:"
                    )
                    lines.append(f"        xpos {round(old[1])}")
                    lines.append(f"        ypos {round(old[3] - CHAR_FRAME * old[2])}")
                    lines.append(f"        zoom {old[2]:.4f}")
                    char_layout[cid] = new_key
                return
        lines.append(f'    show expression {char_image(cid, sprite)} as char{cid} zorder {z}:')
        if animate and old is not None and old[0] == sprite:
            old_left, old_zoom, old_bottom = old[1], old[2], old[3]
            lines.append(f"        xpos {round(old_left)}")
            lines.append(f"        ypos {round(old_bottom - CHAR_FRAME * old_zoom)}")
            lines.append(f"        zoom {old_zoom:.4f}")
            lines.append(
                f"        linear {animate:.3f} xpos {round(left)} "
                f"ypos {round(bottom - CHAR_FRAME * zoom)} zoom {zoom:.4f}"
            )
        else:
            lines.append(f"        xpos {round(left)}")
            lines.append(f"        ypos {round(bottom - CHAR_FRAME * zoom)}")
            lines.append(f"        zoom {zoom:.4f}")
        char_layout[cid] = new_key

    def emit_char_shake(
        cid: int, amplitude: float, vertical: bool, duration: float
    ) -> bool:
        """Shake one visible character in place (Qua modes 2..4)."""
        if cid not in char_state:
            return False
        sprite = char_state[cid]
        layout = layout_characters(char_state, char_pos, char_scale)
        left, zoom = layout[cid]
        bottom = char_y.get(cid, SCREEN_H)
        z = char_z.get(cid, 0)
        lines.append(
            f'    show expression {char_image(cid, sprite)} as char{cid} zorder {z}:'
        )
        lines.append(f"        xpos {round(left)}")
        lines.append(f"        ypos {round(bottom - CHAR_FRAME * zoom)}")
        lines.append(f"        zoom {zoom:.4f}")
        axis = "yoffset" if vertical else "xoffset"
        step = max(0.03, duration / 8.0)
        for k in range(4):
            swing = amplitude * (1.0 - k / 4.0)
            sign = 1 if k % 2 == 0 else -1
            lines.append(f"        linear {step:.2f} {axis} {round(sign * swing)}")
            lines.append(f"        linear {step:.2f} {axis} {round(-sign * swing)}")
        lines.append(f"        linear {step:.2f} {axis} 0")
        char_layout[cid] = (
            sprite, float(left), float(zoom), float(bottom), z,
            float(char_alpha.get(cid, 1.0)),
        )
        lines.append(f"    $ renpy.pause({duration:.2f}, hard=True)")
        return True

    def emit_chars(animate: float | None = None) -> None:
        """Show/move the visible characters at their scripted positions."""
        layout = layout_characters(char_state, char_pos, char_scale)
        for cid in sorted(char_state):
            if cid not in layout:
                continue
            sprite = char_state[cid]
            left, zoom = layout[cid]
            emit_char(cid, sprite, left, zoom, char_z.get(cid, 0), animate)

    def set_front(cid: int | None) -> None:
        """Raise the speaking character above the others.

        ``ChrPri`` is the script's own draw order and wins when present; the
        heuristics below only cover scenes that never author an explicit order.
        """
        nonlocal front_char
        if pri_active:
            return
        if cid == front_char:
            return
        if front_char is not None:
            char_z[front_char] = 0
        front_char = cid if cid in char_state else None
        if front_char is not None:
            char_z[front_char] = 1
        emit_chars()

    def erase_chars(slots: tuple[int, ...], duration: float = 0.0) -> None:
        """Hide the selected character slots and clear their display state."""
        nonlocal front_char, pri_active
        faded = False
        for cid in slots:
            lines.append(f"    hide char{cid}")
            if duration > 0.01 and not faded:
                lines.append(f"    with Dissolve({duration:.2f})")
                faded = True
            char_state.pop(cid, None)
            char_layout.pop(cid, None)
            char_z.pop(cid, None)
            char_alpha.pop(cid, None)
            char_scale.pop(cid, None)
            char_y.pop(cid, None)
            if front_char == cid:
                front_char = None
        if not char_state:
            pri_active = False
            front_char = None

    # Which speaker each display slot currently represents, learned from the
    # sprites it has shown (some sprites are shared between characters, so the
    # whole slot is more reliable than a single image).  A short window lets a
    # slot change character later in the scene.
    slot_votes: dict[int, list[int]] = defaultdict(list)

    # A mode-1 ChrDspw is a single-character entrance.  It is followed almost
    # immediately by that character's normal CharDisp, so use the slot they are
    # about to occupy; otherwise the entrance pose lingers as a duplicate
    # character when the regular sprite is shown in another slot.
    chrdspw_slot: dict[int, int] = {}
    chrdspw_next: dict[int, tuple[int, int | None]] = {}
    for idx, node in enumerate(nodes):
        if node.get("kind") != "command" or node.get("op") != 0x40:
            continue
        if node.get("mode") != 1:
            continue
        sprite = node.get("sprite")
        identity = sprite_identity.get(sprite) if sprite is not None else None
        if identity is not None:
            for follow in nodes[idx + 1 : idx + 201]:
                if follow.get("kind") != "command":
                    continue
                if follow.get("op") in (0x02, 0x2E):
                    break
                if follow.get("op") == 0x04 and sprite_identity.get(
                    follow.get("sprite")
                ) == identity:
                    chrdspw_slot[idx] = follow.get("char_id", 0)
                    break
        for follow in nodes[idx + 1 : idx + 24]:
            if follow.get("kind") != "command":
                continue
            if follow.get("op") == 0x04:
                chrdspw_next[idx] = (
                    follow.get("char_id", 0),
                    sprite_identity.get(follow.get("sprite")),
                )
                break
            if follow.get("op") in (0x02, 0x2E, 0x40):
                break

    # A character display immediately followed by a fade-out is a staging
    # preload for the next scene.  On the PS2 the CPS sprite load is async, so
    # it is normally never seen; our pre-extracted PNG would otherwise pop in
    # during the fade (e.g. Reu before the dining-room transition in o0p0b10).
    prefade_displays: set[int] = set()
    for idx, node in enumerate(nodes):
        if node.get("kind") != "command" or node.get("op") != 0x04:
            continue
        for follow in nodes[idx + 1 : idx + 10]:
            if follow.get("kind") == "text":
                break
            if follow.get("kind") != "command":
                continue
            follow_op = follow.get("op")
            if follow_op in (0x0D, 0x13):
                break
            if follow_op == 0x43:
                prefade_displays.add(idx)
                break
            if follow_op == 0x44:
                break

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

    def emit_say(text: str, voices: list[int]) -> None:
        """Emit one dialogue page, with every voice clip of that page."""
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
        if voices:
            lines.append(f'    voice "assets/voice/v{voices[0]:05d}.ogg"')
            for vid in voices[1:]:
                lines.append(
                    f'    $ renpy.music.queue("assets/voice/v{vid:05d}.ogg", '
                    'channel="voice")'
                )
            flap = speaker if speaker is not None else last_char_id
            if flap in char_state:
                sprite = char_state[flap]
                layout = layout_characters(char_state, char_pos, char_scale)
                left, zoom = layout[flap]
                flap_arg = (
                    str(voices[0])
                    if len(voices) == 1
                    else "(" + ", ".join(str(v) for v in voices) + ",)"
                )
                flap_expr = f"mouth_flap({sprite}, {flap_arg})"
                flap_alpha = char_alpha.get(flap, 1.0)
                if flap_alpha < 0.999:
                    flap_expr = (
                        f"Transform({flap_expr}, alpha={flap_alpha:.3f})"
                    )
                lines.append(
                    f"    show expression {flap_expr} "
                    f"as char{flap} zorder {char_z.get(flap, 0)}:"
                )
                lines.append(f"        xpos {round(left)}")
                lines.append(
                    f"        ypos {round(char_y.get(flap, SCREEN_H) - CHAR_FRAME * zoom)}"
                )
                lines.append(f"        zoom {zoom:.4f}")
                char_layout[flap] = (
                    sprite, float(left), float(zoom),
                    float(char_y.get(flap, SCREEN_H)), char_z.get(flap, 0),
                    float(char_alpha.get(flap, 1.0)),
                )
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

    def flush_pending_text() -> None:
        """Emit a buffered partial ADV line (no \\k/\\p seen yet)."""
        nonlocal pending_text, pending_voice
        if not pending_text and not pending_voices and pending_voice is None:
            return
        text = pending_text
        pending_text = ""
        voices = list(pending_voices)
        pending_voices.clear()
        if pending_voice is not None:
            voices.append(pending_voice)
            pending_voice = None
        if text:
            emit_say(text, voices)

    def flush_nvl_page() -> None:
        """Emit the collected NVL page as one say with 0.8 s paragraph gaps.

        Using one say keeps the NVL screen visible; the ``{w=0.8}`` tags make
        each paragraph appear in turn without a whole-screen transition.
        """
        nonlocal nvl_page
        parts = [part for part in nvl_page if part]
        nvl_page = []
        if not parts:
            return
        lines.append("    nvl clear")
        page = "{w=0.8}\n".join(parts)
        lines.append(f'    nvl_narrator "{renpy_escape(page)}"')
    defined_labels = {
        n["label_id"] for n in nodes if n["kind"] == "command" and n["op"] == 0x08
    }

    # The original drives many camera/character moves with a per-frame script
    # loop: `label: increment var; BgUvAuto; Wait 1; if var != N jump label`.
    # Replaying that loop in Ren'Py would restart the ATL every frame, so the
    # whole body is collapsed into one animation of N frames.
    loop_ops = {0x0A, 0x2F, 0x31, 0x37, 0x38, 0x3B, 0x3D, 0x50}
    collapsed_loops: dict[int, tuple[int, float]] = {}
    for idx, node in enumerate(nodes):
        if node.get("kind") != "command" or node.get("op") != 0x08:
            continue
        j = idx + 1
        while (
            j < len(nodes)
            and nodes[j].get("kind") == "command"
            and nodes[j].get("op") in loop_ops
        ):
            j += 1
        if j >= len(nodes):
            continue
        cond = nodes[j]
        frames = 0
        for body in nodes[idx + 1 : j]:
            if body.get("op") in (0x31, 0x3D):
                frames = max(frames, body.get("frames") or 0)
            elif body.get("op") == 0x38:
                frames = max(frames, body.get("speed") or 0)
        duration = min(6.0, frames / 60.0) if frames else 24 / 60.0
        value = cond.get("var_value") or 0
        if (
            cond.get("kind") == "command"
            and cond.get("op") == 0x32
            and cond.get("label_target") == node.get("label_id")
            and not (value & 0x8000)
            and (value & 0x7FFF) > 0
        ):
            collapsed_loops[idx] = (j, min(6.0, (value & 0x7FFF) / 60.0))
        elif (
            cond.get("kind") == "command"
            and cond.get("op") == 0x30
            and (cond.get("operands") or [0, 0, 0])[2] == 0xFFFFFFFF
        ):
            # IfMmm(..., -1): the script stalls on this command until the
            # animation finishes, then jumps to its label.
            collapsed_loops[idx] = (j, duration)
    active_loop: tuple[int, float] | None = None

    def L(label_id: int) -> str:
        return f"{label}_L{label_id}"

    lines: list[str] = []
    lines.append(f"# Generated from {scene.get('source', 'unknown')}")
    lines.append(f"# Scene: {scene.get('scene', label)}")
    lines.append(f"label {label}:")
    lines.append("    scene black")
    lines.append("    hide fade_overlay onlayer overlay")
    lines.append("    $ nvl_active = False")
    lines.append("")

    pending_choices: list[tuple[int, str | None]] = []
    i = 0
    while i < len(nodes):
        node = nodes[i]

        if active_loop is not None and i == active_loop[0]:
            _, duration = active_loop
            emit_chars(animate=duration)
            lines.append(f"    $ renpy.pause({duration:.2f}, hard=True)")
            active_loop = None
            i += 1
            continue

        forced = active_loop[1] if active_loop is not None else None

        if node["kind"] == "text":
            raw = node.get("text") or ""
            # The engine appends text records to the current window until it
            # sees a \k (wait) or \p (page break).  A record without either is
            # a partial line, e.g. Reu: "Thank you! Tae... +  -ness.".
            terminated = "\\k" in raw or "\\p" in raw
            if not nvl_mode and not terminated:
                pending_text += strip_ps2_markers_keep_space(raw)
                if pending_voice is not None:
                    pending_voices.append(pending_voice)
                    pending_voice = None
                i += 1
                continue
            if pending_text:
                text = tidy(pending_text + strip_ps2_markers_keep_space(raw))
                pending_text = ""
            else:
                text = tidy(strip_ps2_markers(raw))
            voices = list(pending_voices)
            pending_voices.clear()
            if pending_voice is not None:
                voices.append(pending_voice)
                pending_voice = None
            emit_say(text, voices)
            pending_identity = None
            i += 1
            continue

        op = node["op"]

        if op == 0x08:  # label definition
            flush_pending_text()
            lines.append("")
            lines.append(f"label {L(node['label_id'])}:")
            if i in collapsed_loops:
                active_loop = collapsed_loops[i]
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

        if op == 0x48:  # JEqu: compare two script operands, jump if equal
            mode = node.get("mode")
            a = node.get("var_a")
            b = node.get("var_b")
            target = node.get("label_target")
            if mode == 0 and target in defined_labels:
                rhs = (
                    f"gv.get({b}, 0)"
                    if b is not None
                    else str(s16(node.get("operand_b") or 0))
                )
                lines.append(f"    if gv.get({a}, 0) == {rhs}:")
                lines.append(f"        jump {L(target)}")
            elif mode != 0:
                lines.append(
                    f"    # JEqu mode {mode} not implemented "
                    f"(offset {node.get('offset')})"
                )
            i += 1
            continue

        if op == 0x55:  # Jlbig: jump when one operand is smaller than the other
            mode = node.get("mode")
            a = node.get("var_a")
            b = node.get("var_b")
            target = node.get("label_target")
            if mode in (0, 1) and target in defined_labels:
                lhs = f"gv.get({a}, 0)"
                rhs = (
                    f"gv.get({b}, 0)"
                    if b is not None
                    else str(s16(node.get("operand_b") or 0))
                )
                condition = f"{rhs} < {lhs}" if mode == 0 else f"{lhs} < {rhs}"
                lines.append(f"    if {condition}:")
                lines.append(f"        jump {L(target)}")
            else:
                lines.append(
                    f"    # Jlbig mode {mode} at {node.get('offset')} not implemented"
                )
            i += 1
            continue

        if op == 0x30:  # IfMmm outside a collapsed animation loop
            idx = node.get("var_index")
            val = node.get("var_value")
            target = node.get("label_target")
            if target is not None and target in defined_labels:
                expr = f"gv.get({val & 0x7FFF}, 0)" if val & 0x8000 else str(val)
                lines.append(f"    if gv.get({idx}, 0) != {expr}:")
                lines.append(f"        jump {L(target)}")
            else:
                # No target means the script stalls on this frame counter;
                # the collapsed loops normally consume these.
                lines.append("    $ renpy.pause(0.016, hard=True)")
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
            flush_pending_text()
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

        if op in (0x41, 0x49):  # SeSta: start a scripted sound effect
            se_id = (node.get("operands") or [None])[0]
            if isinstance(se_id, int) and str(se_id) in se_available:
                lines.append(f'    play sound "assets/se/se_{se_id:03d}.ogg"')
            i += 1
            continue

        if op == 0x42:  # SeStp
            lines.append("    stop sound")
            i += 1
            continue

        if op == 0x61:  # Eos: a non-zero operand marks a route ending
            operand = (node.get("operands") or [0])[0]
            if operand:
                lines.append("    call mmm_ending")
                lines.append("    return")
            i += 1
            continue

        if op == 0x3A:  # MoviePlay
            video_id = (node.get("operands") or [None])[0]
            if video_id in (0x240, 0x241):
                # The opening clip is silent; the original plays the CD-XA OP
                # song (A982) under it (the CD folder version when enabled).
                lines.append('    $ mmm_play_song("op")')
                lines.append(
                    f'    $ renpy.movie_cutscene("assets/video/title_{video_id:03x}.mpg", stop_music=False)'
                )
                lines.append("    stop music")
            else:
                lines.append(f"    # movie {video_id} not extracted")
            i += 1
            continue

        if op == 0x38:  # ChrPos0Auto: slide to the scripted x over N frames
            cid = node["char_id"]
            frames = node.get("speed") or 0
            duration = forced if forced is not None else (
                min(4.0, frames / 60.0) if frames > 0 else None
            )
            char_pos[cid] = node["x_center"]
            char_y[cid] = node.get("y_center", SCREEN_H)
            if cid in char_state and forced is None:
                emit_chars(animate=duration)
            i += 1
            continue

        if op == 0x3F:  # ChrPos0: instant position
            cid = node["char_id"]
            char_pos[cid] = node["x_center"]
            char_y[cid] = node.get("y_center", SCREEN_H)
            if cid in char_state:
                emit_chars()
            i += 1
            continue

        if op == 0x3D:  # ChrSclAuto: animate the artwork scale
            cid = node["char_id"]
            frames = node.get("frames") or 0
            if node.get("indirect"):
                frames = 24
            duration = forced if forced is not None else (
                min(4.0, frames / 60.0) if frames > 0 else None
            )
            char_scale[cid] = max(0.05, float(node.get("scale") or 1.0))
            if cid in char_state and forced is None:
                emit_chars(animate=duration)
            i += 1
            continue

        if op == 0x3E:  # ChrPri: scripted per-slot draw order (0 = front)
            ranks = node.get("ranks") or []
            for cid, rank in enumerate(ranks[:3]):
                # The engine submits draw packets at 0xff - (rank + 0x5f);
                # later packets are drawn on top, so rank 0 is nearest.
                char_z[cid] = 2 - max(0, min(2, int(rank)))
            pri_active = True
            front_char = None
            emit_chars()
            i += 1
            continue

        if op == 0x46:  # ChrErsW: erase two/all character slots, optionally fading
            mode = node.get("erase_mode") or 0
            frames = node.get("erase_frames") or 0
            slots = {
                0: (0, 1), 1: (0, 2), 2: (0, 1),
                3: (1, 2), 4: (0, 2), 5: (1, 2),
            }.get(mode, (0, 1, 2))
            erase_chars(tuple(slots), min(2.0, frames / 60.0) if frames else 0.0)
            i += 1
            continue

        if op == 0x4A:  # ChrCol: dim the selected character slots
            mode = node.get("color_mode") or 0
            level = node.get("color_level") or 0
            alpha = {2: 0.75, 4: 0.5, 5: 0.5}.get(level, 1.0)
            slots = {
                0: (0,), 1: (0,), 2: (1,), 3: (2,), 4: (0, 1),
            }.get(mode, (0, 1, 2))
            for cid in slots:
                char_alpha[cid] = alpha
            emit_chars()
            i += 1
            continue

        if op == 0x4E:  # ChrDspEx: slot cut-in/close-up
            sprite = node.get("sprite")
            cid = node.get("char_id", 0)
            if sprite is not None and str(sprite) in char_available and cid in (0, 1, 2):
                x_center = node.get("x") or 0
                if x_center:
                    char_pos[cid] = x_center
                char_y[cid] = max(0, min(SCREEN_H + 64, node.get("y_anchor") or SCREEN_H))
                char_scale[cid] = max(0.05, float(node.get("scale") or 1.0))
                char_state[cid] = sprite
                note_sprite(cid, sprite)
                emit_chars()
            else:
                lines.append(f"    # ChrDspEx sprite {sprite} not extracted")
            i += 1
            continue

        if op == 0x57:  # ObjErs0: erase one or more slots immediately
            erase_chars(tuple(node.get("erase_slots") or ()))
            i += 1
            continue

        if op == 0x59:  # ChrAnm0: lip-sync start/stop, already handled by voice
            i += 1
            continue

        if op == 0x5C:  # ChrScln: instant character scale
            cid = node.get("char_id", 0)
            char_scale[cid] = max(0.05, float(node.get("scale") or 1.0))
            if cid in char_state:
                emit_chars()
            i += 1
            continue

        if op == 0x04:  # show / update character expression
            sprite = node.get("sprite")
            char_id = node.get("char_id", -1)
            if i in prefade_displays and char_id not in char_state:
                # Preload for the next scene; the PS2 build would not have
                # finished loading it before the fade.
                i += 1
                continue
            if sprite is not None and str(sprite) in char_available:
                x_center = node.get("x_center") or 0
                if x_center:
                    char_pos[char_id] = x_center
                changing = char_id in char_state and char_state.get(char_id) != sprite
                if char_id not in char_state or changing:
                    # A fresh CharDisp resets the object to the engine's
                    # default scale (oscrCharDisp calls Obj_scale(0x1000)) and
                    # bottom anchor (setObjXY(..., 480)), so a ChrSclAuto zoom
                    # or a scripted vertical move applies to the shot in
                    # progress rather than to whoever is displayed next.
                    char_scale.pop(char_id, None)
                    char_y.pop(char_id, None)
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
                char_alpha.pop(char_id, None)
                char_scale.pop(char_id, None)
                char_y.pop(char_id, None)
                if front_char == char_id:
                    front_char = None
                if not char_state:
                    pri_active = False
                emit_chars()
            i += 1
            continue

        if op == 0x40:  # ChrDspw: sprite cut-in / alternate character display
            sprite = node.get("sprite")
            if sprite is not None and str(sprite) in char_available:
                identity = sprite_identity.get(sprite)
                cid = node.get("char_id", 0)
                resolved = False
                if identity is not None:
                    matching = [
                        c for c, shown in char_state.items()
                        if sprite_identity.get(shown) == identity
                        or slot_identity(c) == identity
                    ]
                    if matching:
                        cid = matching[0]
                        resolved = True
                if not resolved and node.get("mode") == 1:
                    preferred = chrdspw_slot.get(i)
                    if preferred is None:
                        nxt = chrdspw_next.get(i)
                        if nxt is not None:
                            slot, next_identity = nxt
                            if (
                                identity is None
                                or next_identity is None
                                or next_identity == identity
                            ):
                                preferred = slot
                    if preferred is not None:
                        current = char_state.get(preferred)
                        if (
                            current is None
                            or identity is None
                            or sprite_identity.get(current) == identity
                            or slot_identity(preferred) == identity
                        ):
                            cid = preferred
                x_center = node.get("x") or 0
                # 0 means "keep the current position"; wildly off-screen
                # values are entrance-animation starts, not display positions.
                # Only a slot without a stored position gets the cut-in x:
                # re-displaying a positioned character must not teleport them
                # (Tae was being moved onto Reu at x=128 in o0p0b08).
                if (
                    cid not in char_pos
                    and x_center
                    and -128 <= x_center <= SCREEN_W + 128
                ):
                    char_pos[cid] = x_center
                # ChrDspw re-anchors the sprite at the bottom of the screen.
                char_y.pop(cid, None)
                if char_state.get(cid) != sprite:
                    char_state[cid] = sprite
                    note_sprite(cid, sprite)
                    emit_chars()
            else:
                lines.append(f"    # ChrDspw sprite {sprite} not extracted")
            i += 1
            continue

        if op == 0x47:  # ChrDspt: display/update up to three characters at once
            ops = node.get("operands") or []
            if len(ops) >= 6:
                # operand 0 mode, operands 1-2 are three packed sprite ids,
                # operands 3-5 are their x positions (0 = keep current).
                sprites = [
                    (ops[1] >> 16) & 0xFFFF,
                    ops[1] & 0xFFFF,
                    ops[2] & 0xFFFF,
                ]
                # ChrDspt positions are in the engine's 1280x960 character
                # space; halve them for the 640x480 screen.
                xs = [
                    (value - 0x100000000 if value >= 0x80000000 else value) // 2
                    for value in ops[3:6]
                ]
                # Mode decides which display slot each entry occupies.
                order = {2: (0, 2, 1), 3: (1, 0, 2)}.get(ops[0], (0, 1, 2))
                for sprite, x, cid in zip(sprites, xs, order):
                    if not sprite or str(sprite) not in char_available:
                        continue
                    if x:
                        char_pos[cid] = x
                    char_y.pop(cid, None)
                    char_scale.pop(cid, None)
                    char_state[cid] = sprite
                    note_sprite(cid, sprite)
                emit_chars()
            i += 1
            continue

        if op == 0x50:  # VibMac: screen shake
            strength = node.get("strength") or 0
            if strength:
                lines.append("    with vpunch" if strength >= 2 else "    with hpunch")
            i += 1
            continue

        if op == 0x4D:  # Qua: screen or character shake
            mode = node.get("qua_mode") or 0
            cid = node.get("qua_slot") or 0
            x_center = node.get("qua_x")
            lines.append(f"    # Qua (0x4D) mode {mode}")
            if mode in (2, 3, 4) and cid in char_state:
                if x_center is not None:
                    char_pos[cid] = x_center
                duration = 0.67 if mode == 2 else (0.33 if mode == 3 else 0.17)
                if not emit_char_shake(
                    cid, 8.0 if mode != 4 else 5.0, mode == 4, duration
                ):
                    lines.append("    with vpunch")
                    lines.append("    $ renpy.pause(0.25, hard=True)")
            else:
                lines.append("    with hpunch" if mode in (0, 1) else "    with vpunch")
                lines.append("    $ renpy.pause(0.30, hard=True)")
            i += 1
            continue

        if op == 0x4C:  # EffQuaSta: start a screen quake
            mode = node.get("qua_mode") or 0
            frames = node.get("qua_frames") or 0
            duration = max(0.2, min(1.0, frames / 60.0))
            lines.append(f"    # EffQuaSta (0x4C) mode {mode}")
            lines.append("    with vpunch" if mode in (0, 4) else "    with hpunch")
            lines.append(f"    $ renpy.pause({duration:.2f}, hard=True)")
            i += 1
            continue

        if op == 0x15 and forced is None:  # PlusEffect: ambient light/rain
            effect_type = node.get("effect_type") or 0
            effect_mode = node.get("effect_mode") or 0
            frames = node.get("frames") or 0
            name = {
                1: "effect_sunlight",
                2: "effect_rain",
                3: "effect_hanei",
            }.get(effect_type, "effect_hanei")
            if effect_mode == 1 or frames < 0:
                lines.append("    # PlusEffect (0x15) stop")
                lines.append("    $ mmm_set_effect(None)")
            else:
                lines.append(f"    # PlusEffect (0x15) type {effect_type}")
                lines.append(f'    $ mmm_set_effect("{name}")')
            i += 1
            continue

        if op == 0x16:  # PlusEffect continuation
            i += 1
            continue

        if op == 0x70:  # PlusEffect stop: clear any ambient effect
            lines.append("    # PlusEffect stop (0x70)")
            lines.append("    $ mmm_set_effect(None)")
            i += 1
            continue

        if op == 0x5A:  # EffectMMM0: weather/rain particles
            # Types 2, 4 and 5 all drive the engine's rain particles
            # (mefeAme); the per-type operands select density/speed, not a
            # one-shot flash.  Keep the overlay until 0x70 stops it.
            lines.append(
                f"    # EffectMMM0 (0x5A) type {node.get('effect_type')}"
            )
            lines.append('    $ mmm_set_effect("effect_rain")')
            i += 1
            continue

        if op == 0x54:  # Rrnd: random value/division for the card game
            rnd_op = node.get("rnd_op")
            target = node.get("rnd_target")
            value = node.get("rnd_value") or 0
            var = node.get("rnd_var")
            bound = f"gv.get({var}, 0)" if var is not None else str(value)
            if rnd_op == 0:
                lines.append(
                    f"    $ gv[{target}] = renpy.random.randrange(0, max(1, {bound}))"
                )
            elif rnd_op == 1:
                lines.append(
                    f"    $ gv[{target}] = gv.get({target}, 0) // max(1, {bound})"
                )
            else:
                lines.append(f"    # Rrnd op {rnd_op} (card display) not ported")
            i += 1
            continue

        if op == 0x43:  # FadeOut: fade the scene to black
            frames = node.get("frames") or 0
            duration = min(6.0, max(0.05, frames / 60.0 if frames else 0.3))
            if not fade_shown:
                lines.append("    show fade_overlay onlayer overlay:")
                lines.append("        alpha 0.0")
                lines.append(f"        linear {duration:.2f} alpha 1.0")
            else:
                lines.append("    show fade_overlay onlayer overlay:")
                lines.append("        alpha 1.0")
            lines.append(f"    $ renpy.pause({duration:.2f}, hard=True)")
            fade_shown = True
            fade_out_active = True
            i += 1
            continue

        if op == 0x44:  # FadeIn: reveal the scene through the black overlay
            frames = node.get("frames") or 0
            duration = min(6.0, max(0.05, frames / 60.0 if frames else 0.3))
            if not fade_shown:
                lines.append("    show fade_overlay onlayer overlay:")
                lines.append("        alpha 1.0")
            lines.append(f"    hide fade_overlay onlayer overlay with Dissolve({duration:.2f})")
            fade_shown = False
            fade_out_active = False
            i += 1
            continue

        if op == 0x34:  # FiltIn: fade a dimming filter over the live scene
            frames = node.get("frames") or 1
            duration = min(3.0, max(0.02, frames / 60.0))
            lines.append("    # FiltIn (0x34)")
            if not filter_shown:
                lines.append("    show filter_overlay onlayer overlay:")
                lines.append("        alpha 0.0")
                filter_shown = True
            lines.append("    show filter_overlay onlayer overlay:")
            lines.append(f"        linear {duration:.2f} alpha 0.45")
            i += 1
            continue

        if op == 0x35:  # FiltOut: remove the dimming filter
            frames = node.get("frames") or 1
            duration = min(3.0, max(0.02, frames / 60.0))
            lines.append("    # FiltOut (0x35)")
            if filter_shown:
                lines.append(
                    f"    hide filter_overlay onlayer overlay with Dissolve({duration:.2f})"
                )
                filter_shown = False
            i += 1
            continue

        if op == 0x03:  # BgFadeOff: background fades are scene transitions here
            lines.append("    # BgFadeOff (0x03)")
            i += 1
            continue

        if op == 0x45:  # ViewTR: camera + character zoom transition
            uv0 = node.get("uv0") or [0, 0]
            uv1 = node.get("uv1") or [SCREEN_W, SCREEN_H]
            rect = (uv0[0], uv0[1], max(1, uv1[0]), max(1, uv1[1]))
            frames = node.get("frames") or 0
            duration = min(4.0, max(0.05, frames / 60.0)) if frames else 0.4
            old_w = max(1, bg_rect[2])
            new_w = max(1, rect[2])
            lines.append(f"    # ViewTR (0x45) mode {node.get('view_mode')}")
            if bg_stem and abs(old_w - new_w) > 1:
                factor = old_w / new_w
                for cid in list(char_state):
                    char_scale[cid] = max(0.05, char_scale.get(cid, 1.0) * factor)
                emit_chars(animate=duration)
            moved = emit_camera(rect, duration)
            if moved:
                lines.append(f"    $ renpy.pause({duration:.2f}, hard=True)")
            bg_rect = rect
            i += 1
            continue

        if op == 0x31:  # BgUvAuto: animate the CG/background camera
            uv0 = node.get("bg_uv0") or [0, 0]
            uv1 = node.get("bg_uv1") or [SCREEN_W, SCREEN_H]
            rect = (uv0[0], uv0[1], max(1, uv1[0]), max(1, uv1[1]))
            frames = node.get("frames") or 0
            if node.get("indirect"):
                frames = 24
            duration = forced if forced is not None else (
                min(4.0, max(0.05, frames / 60.0)) if frames else 0.4
            )
            moved = emit_camera(rect, duration)
            if moved and forced is None:
                nxt = nodes[i + 1] if i + 1 < len(nodes) else None
                paced = (
                    nxt is not None
                    and nxt.get("kind") == "command"
                    and nxt.get("op") in (0x2F, 0x3B)
                )
                if not paced:
                    lines.append(f"    $ renpy.pause({duration:.2f}, hard=True)")
            bg_rect = rect
            i += 1
            continue

        if op == 0x6D:  # BgUvSet: jump the camera to a rectangle
            vals = node.get("bg_rect") or [0, 0, SCREEN_W, SCREEN_H]
            rect = (vals[0], vals[1], max(1, vals[2]), max(1, vals[3]))
            bg_rect = rect
            last_camera = None
            if bg_stem:
                if rect == (0, 0, SCREEN_W, SCREEN_H):
                    lines.append(f"    show {bg_stem} as bg")
                else:
                    x, y, w, h = rect
                    zx = SCREEN_W / w
                    zy = SCREEN_H / h
                    lines.append(
                        f'    show expression Transform(Crop(({x}, {y}, {w}, {h}), "{bg_stem}"), '
                        f"xzoom={zx:.4f}, yzoom={zy:.4f}) as bg"
                    )
            i += 1
            continue

        if op == 0x37:  # BgUvSave
            bg_saved_rect = bg_rect
            i += 1
            continue

        if op == 0x3C:  # ViewBgChar: move the camera and show a character
            uv0 = node.get("bg_uv0") or [0, 0]
            uv1 = node.get("bg_uv1") or [SCREEN_W, SCREEN_H]
            rect = (uv0[0], uv0[1], max(1, uv1[0]), max(1, uv1[1]))
            frames = node.get("frames") or 0
            duration = forced if forced is not None else (
                min(4.0, max(0.05, frames / 60.0)) if frames else 0.4
            )
            emit_camera(rect, duration)
            bg_rect = rect
            cid = node.get("char_id", -1)
            sprite = node.get("sprite")
            if (
                sprite is not None
                and not (sprite & 0x8000)
                and str(sprite) in char_available
            ):
                char_state[cid] = sprite
                note_sprite(cid, sprite)
                emit_chars(animate=duration)
            elif sprite is not None and not (sprite & 0x8000):
                lines.append(f"    # view sprite {sprite} not extracted")
            i += 1
            continue

        bg_id = node.get("bg_id")
        if bg_id is not None:
            flush_pending_text()
            entry = manifest.get(str(bg_id))
            rect = (0, 0, SCREEN_W, SCREEN_H)
            if bg_id == 0:
                # CG id 0 means "no CG"; showing cg_000 (the logo on white)
                # would be wrong.
                lines.append("    scene black" if fade_out_active else "    scene black with fade")
                bg_stem = None
                bg_rect = rect
                last_camera = None
            elif entry:
                stem = Path(entry["file"]).stem
                uv0 = node.get("uv0")
                uv1 = node.get("uv1")
                if (
                    node.get("op") == 0x2E
                    and uv0 and uv1
                    and len(uv0) == 2 and len(uv1) == 2
                    and uv1[0] > 0 and uv1[1] > 0
                ):
                    # op 0x2E carries the source rectangle (x, y, w, h) that
                    # fills the screen: the scripted camera zoom.
                    rect = (uv0[0], uv0[1], uv1[0], uv1[1])
                transition = "Dissolve(0.50)"
                if node.get("op") == 0x02:
                    if node.get("mode") == 1:
                        # Op 0x02 mode 1 asks for a fade through black rather
                        # than a crossfade.
                        transition = "fade"
                    else:
                        fade_type = node.get("fade") or 0
                        seconds = {
                            0: 0.45,
                            1: 0.45,
                            2: 0.50,
                            3: 0.55,
                            4: 0.60,
                            9: 0.45,
                            0x90001: 0.45,
                        }.get(fade_type, 0.50)
                        transition = f"Dissolve({seconds:.2f})"
                background_statement(stem, rect, transition)
                bg_stem = stem
                bg_rect = rect
                last_camera = None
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
            char_alpha.clear()
            char_scale.clear()
            char_y.clear()
            # Characters are re-shown by a later CharDisp command.  A stored
            # position that was only used to slide someone off-screen must not
            # be reused when they come back; the engine starts them at the
            # default position again.
            for cid in list(char_pos):
                if char_pos[cid] < -128 or char_pos[cid] > SCREEN_W + 128:
                    char_pos.pop(cid, None)
            front_char = None
            pri_active = False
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
                    lines.append(
                        f'    $ mmm_play_bgm({bgm_id}, "{intro}", "{loop}")'
                    )
                else:
                    lines.append(f'    $ mmm_play_bgm({bgm_id})')
                current_bgm = bgm_id
            elif not filename:
                lines.append(f"    # bgm {bgm_id} not rendered")
        elif op == 0x14:  # BgmStop
            if current_bgm is not None:
                lines.append("    stop music fadeout 0.5")
                current_bgm = None
        elif op == 0x3B and node.get("wait_frames"):
            if forced is None:
                lines.append(f"    pause {node['wait_frames'] / 60.0:.2f}")
        elif op == 0x2F and node.get("operands") and forced is None:
            # MmmWait: wait N frames while animations keep running.
            frames = node["operands"][0]
            if frames:
                lines.append(f"    pause {min(2.0, frames / 60.0):.2f}")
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

    flush_pending_text()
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
    lines = ["# Generated character definitions.", "define narrator = Character(None" + CHARACTER_CTC + ")", ""]
    for name in speakers:
        safe = ident(name, used)
        if safe == "narrator":
            continue
        lines.append(
            f'define {safe} = Character({json.dumps(name, ensure_ascii=False)}{CHARACTER_CTC})'
        )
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
    parser.add_argument("--se-manifest", type=Path, help="manifest from tools/se_script_extract.py")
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
    se_manifest = None
    if args.se_manifest and args.se_manifest.exists():
        se_manifest = json.loads(args.se_manifest.read_text(encoding="utf-8"))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        render(scene, args.label, manifest, char_manifest, voice_manifest, bgm_manifest,
               se_manifest=se_manifest),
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
