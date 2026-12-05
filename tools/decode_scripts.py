"""Decode KID/KID PS2 OLM script arrays into a small JSON IR.

The script is a 32-bit word stream executed by ``oscrExeCommand``.  Two kinds of
entry appear:

* a command: ``0xF0000000 | opcode`` followed by ``N`` operand words, where ``N``
  was derived from the dispatcher jump table and each handler's
  ``scr_adrIndex`` advance (see ``docs/opcode-map.md``);
* a text record: a 4-word tuple ``(string_ptr, 0, 0, line_index)``.  Pointer
  words (``0x00100000 .. 0x7fffffff``) take the dedicated text path in
  ``oscrExeCommand``; they are *not* opcodes.

Block 0 of ``OLM/O1`` (``0x4680..0x6CEC``) is the command area of the first
scene; the bytes that follow are the scene's string pool.

Example:
    python tools/decode_scripts.py \
        --overlay work/iso/OLM/O1 \
        --start 0x4680 \
        --end 0x6cec \
        --scene sc0101 \
        --out work/sc0101.json
"""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path
from typing import Any

OVERLAY_BASE = 0x4D3600
OPCODE_BASE = 0xF0000000
MEMORIES_SADR = 0x2D44D0
PROGRAM_BLOCKS = 18

# Total words consumed by an opcode word *plus* its operands.  Derived from the
# dispatcher jump table at 0x30A340 and the ``scr_adrIndex`` advance in each
# handler; the values below were cross-checked by requiring a clean linear parse
# of the first scene.  See docs/opcode-map.md.
OPCODE_LENGTHS: dict[int, int] = {
    0x00: 3, 0x01: 4, 0x02: 4, 0x03: 2, 0x04: 3, 0x05: 3, 0x06: 4,
    0x07: 2, 0x08: 2, 0x09: 3, 0x0A: 3, 0x0B: 2, 0x0C: 2, 0x0D: 3,
    0x0F: 3, 0x10: 2, 0x12: 2, 0x13: 2, 0x14: 2, 0x15: 4, 0x16: 1,
    0x17: 4, 0x1E: 2,
    0x2B: 1, 0x2C: 2, 0x2D: 2, 0x2E: 4, 0x2F: 2, 0x30: 4, 0x31: 4,
    0x32: 3, 0x33: 2, 0x34: 2, 0x35: 2, 0x36: 2, 0x37: 1, 0x38: 4, 0x39: 2,
    0x3A: 2, 0x3B: 2, 0x3C: 5, 0x3D: 4, 0x3E: 2, 0x3F: 4, 0x40: 6,
    0x41: 3, 0x42: 1, 0x43: 3, 0x44: 2, 0x45: 5, 0x46: 2, 0x47: 7,
    0x48: 4, 0x49: 3, 0x4A: 2, 0x4B: 1, 0x4C: 6, 0x4D: 2, 0x4E: 6,
    0x4F: 4, 0x50: 2, 0x51: 2, 0x52: 3, 0x53: 1, 0x54: 3, 0x55: 4,
    0x56: 4, 0x57: 2, 0x58: 1, 0x59: 2, 0x5A: 8, 0x5B: 2, 0x5C: 3,
    0x5D: 2, 0x5E: 2, 0x5F: 2, 0x61: 2, 0x6C: 2, 0x6D: 5, 0x6E: 3,
    0x6F: 3, 0x70: 2, 0x71: 3,
}

OPCODE_NAMES: dict[int, str] = {
    0x00: "SentakuWrite", 0x01: "SentakuDisp", 0x02: "BgFadeOn", 0x03: "BgFadeOff",
    0x04: "CharDispOn", 0x05: "CharDispOff", 0x06: "SetScript", 0x07: "TitleFlagManage",
    0x08: "LabelDef", 0x0D: "XA", 0x0F: "CgDisp", 0x10: "CgMove", 0x12: "XaStop",
    0x13: "BgmPlay", 0x14: "BgmStop", 0x15: "PlusEffect", 0x16: "PlusEffectCont",
    0x1E: "MendInit",
    0x2C: "GotoLvl", 0x2D: "GetRnd", 0x2E: "BgDispEx", 0x2F: "MmmWait",
    0x30: "IfMmm", 0x31: "BgUvAuto", 0x32: "Jnequ", 0x34: "FiltIn", 0x35: "FiltOut",
    0x37: "BgUvSave", 0x38: "ChrPos0Auto", 0x39: "ChrPosSave",
    0x3B: "Wait", 0x3C: "ViewBgChar", 0x3D: "ChrSclAuto", 0x3E: "ChrPri",
    0x3F: "ChrPos0", 0x40: "ChrDspw", 0x41: "SeSta", 0x42: "SeStp",
    0x43: "FadeOut", 0x44: "FadeIn", 0x45: "ViewTR", 0x46: "ChrErsW", 0x47: "ChrDspt",
    0x48: "JEqu", 0x49: "SeSta2", 0x4A: "ChrCol", 0x4B: "TextSave", 0x4C: "EffQuaSta",
    0x4D: "Qua", 0x4E: "ChrDspEx", 0x4F: "CgDsp", 0x50: "VibMac", 0x51: "VoSta",
    0x52: "VoPly", 0x53: "VoStp", 0x55: "Jlbig", 0x57: "ObjErs0",
    0x58: "XaEndCheck", 0x59: "ChrAnm0", 0x5A: "EffectMMM0", 0x5C: "ChrScln", 0x5D: "ChrScrnSave",
    0x5E: "QuickSave", 0x61: "Eos", 0x6C: "Label", 0x6D: "BgUvSet",
    0x6E: "IfNotZero", 0x6F: "GotoLvl2", 0x70: "PlusEffectStop", 0x71: "IfZero",
}

TEXT_RECORD_WORDS = 4


def read_word(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def is_opcode(word: int) -> bool:
    return OPCODE_BASE <= word < OPCODE_BASE + 0x100


def is_pointer(word: int) -> bool:
    """Words in this range take the text-record path in ``oscrExeCommand``."""
    return 0x00100000 <= word < 0x80000000


def command_length(data: bytes, pos: int, op: int) -> int | None:
    """Words in a command, including the opcode.

    Most opcodes have a fixed operand count.  ``0x4D Qua`` and
    ``0x5A EffectMMM0`` select it from the first operand.
    """
    length = OPCODE_LENGTHS.get(op)
    if length is None:
        return None
    if op == 0x4D and pos + 4 < len(data):
        # Modes 2..4 also carry the character's x position.
        return 3 if (read_word(data, pos + 4) >> 24) >= 2 else 2
    if op == 0x5A and pos + 8 < len(data):
        kind = read_word(data, pos + 8) & 0xFFFF
        if kind == 4:
            return 14
        if kind == 5:
            return 12
    return length


def looks_like_code(data: bytes, pos: int, end: int, steps: int = 6) -> bool:
    """Heuristic: does a plausible command stream start at ``pos``?

    Used to resume after a block's inline data/string pool.  Requiring several
    consecutive valid commands/records avoids mistaking string bytes for code.
    """
    q = pos
    for _ in range(steps):
        if q + 4 > end:
            return False
        word = read_word(data, q)
        if is_opcode(word):
            length = command_length(data, q, word - OPCODE_BASE)
            if length is None:
                return False
            q += 4 * length
        elif is_pointer(word):
            q += 4 * TEXT_RECORD_WORDS
        else:
            return False
    return True


def read_cstring(data: bytes, offset: int) -> str | None:
    """Read a NUL-terminated printable string at file offset, if plausible."""
    if offset < 0 or offset >= len(data):
        return None
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    raw = data[offset:end]
    if not raw:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        # The fan translation leaves occasional non-UTF-8 bytes in otherwise
        # valid records; keep the readable text and its \k/\p markers.
        text = raw.decode("utf-8", "replace")
    if not text:
        return None
    if not any(ch.isprintable() or ch.isspace() for ch in text):
        return None
    return text


def resolve_pointer(data: bytes, word: int, elf=None) -> str | None:  # type: ignore[no-untyped-def]
    if OVERLAY_BASE <= word < OVERLAY_BASE + len(data):
        return read_cstring(data, word - OVERLAY_BASE)
    # Shared strings (e.g. the bare \k\p page markers) live in the main ELF
    # rather than the per-block overlay string pool.
    if elf is not None:
        try:
            raw = elf.read_vaddr(word, 256)
        except KeyError:
            return None
        return read_cstring(raw, 0)
    return None


def operand_semantics(op: int, operands: list[int]) -> dict[str, Any]:
    """Best-effort typed view of a command's operands (core gameplay only)."""
    def s16(v: int) -> int:
        v &= 0xFFFF
        return v - 0x10000 if v & 0x8000 else v

    if op == 0x02:  # BgFadeOn: cg id in operand[1]
        return {
            "bg_id": operands[1] & 0xFFFF,
            "fade": operands[0],
            "fade_type": operands[0] & 0xFFFF,
            "mode": operands[2] if len(operands) > 2 else None,
        }
    if op == 0x03:  # BgFadeOff: single operand
        return {"fade": operands[0]}
    if op in (0x04, 0x05):  # CharDispOn/Off
        return {
            "char_id": operands[0] & 0xFFFF,
            "char_flags": operands[0] >> 16,
            "sprite": operands[1] & 0xFFFF,
            # 0 means "do not change the position"; other values are the
            # explicit centre x carried in the high half.
            "x_center": s16(operands[1] >> 16),
        }
    if op == 0x31:  # BgUvAuto: target UV rectangle + duration in frames
        return {
            "bg_uv0": [operands[0] >> 16, operands[0] & 0xFFFF],
            "bg_uv1": [operands[1] >> 16, operands[1] & 0xFFFF],
            "frames": operands[2] & 0x7FFF,
            "indirect": bool(operands[2] & 0x8000),
        }
    if op == 0x6D:  # BgUvSet: x, y, width, height
        return {"bg_rect": [v & 0xFFFF for v in operands]}
    if op == 0x37:  # BgUvSave: remember the current UV rectangle
        return {"bg_uv_save": True}
    if op == 0x38:  # ChrPos0Auto: x is 16.16 fixed point, speed in frames
        return {
            "x_center": s16(operands[0] >> 16),
            "y_center": 480 + s16(operands[0] & 0xFFFF),
            "speed": operands[1] & 0xFFFF,
            "char_id": operands[2],
        }
    if op == 0x3C:  # ViewBgChar: sprite + slot, UV rectangle, frames
        return {
            "char_id": operands[0] >> 16,
            "sprite": operands[0] & 0xFFFF,
            "bg_uv0": [operands[1] >> 16, operands[1] & 0xFFFF],
            "bg_uv1": [operands[2] >> 16, operands[2] & 0xFFFF],
            "frames": operands[3] & 0xFFFF,
        }
    if op == 0x3F:  # ChrPos0: instant position
        y = operands[2] if len(operands) > 2 else 480
        if y in (0, 480) or (y & 0x40000000):
            y = 480
        else:
            y = 480 + s16(y)
        return {"char_id": operands[0], "x_center": s16(operands[1]), "y_center": y}
    if op == 0x3D:  # ChrSclAuto: scale is 1/512 units, frames in operand[2]
        return {
            "char_id": operands[0],
            "scale": (operands[1] >> 16) / 512.0,
            "frames": operands[2] & 0x7FFF,
            "indirect": bool(operands[2] & 0x8000),
        }
    if op == 0x3E:  # ChrPri: one byte of draw rank per character slot
        word = operands[0]
        return {
            # Lower rank is nearer the viewer (oscrChrPri stores rank + 0x5f
            # and ObjTblConv2 submits it as 0xff - priority).
            "ranks": [(word >> 16) & 0xFF, (word >> 8) & 0xFF, word & 0xFF],
        }
    if op == 0x46:  # ChrErsW: erase mode + optional fade length in frames
        return {
            "erase_mode": operands[0] >> 16,
            "erase_frames": operands[0] & 0xFFFF,
        }
    if op == 0x4A:  # ChrCol: which slots + colour/alpha preset
        return {
            "color_mode": operands[0] >> 16,
            "color_level": operands[0] & 0xFFFF,
        }
    if op == 0x4E:  # ChrDspEx: slot cut-in (slot|sprite, x, scale, anchor, mode)
        return {
            "char_id": ((operands[0] >> 16) & 0xFFFF) - 1,
            "sprite": operands[0] & 0xFFFF,
            "x": operands[1] & 0xFFFF,
            "scale": (operands[2] & 0xFFFF) / 512.0,
            "y_anchor": 224 + (operands[3] & 0xFFFF),
            "ex_mode": operands[4] if len(operands) > 4 else 0,
        }
    if op == 0x57:  # ObjErs0: erase one or more character slots
        return {"erase_slots": {0: (0,), 1: (1,), 2: (0, 1), 3: (0, 1, 2)}.get(
            operands[0], ()
        )}
    if op == 0x5C:  # ChrScln: instant scale (512 = 1.0)
        return {
            "char_id": operands[0] & 0xFFFF,
            "scale": (operands[1] >> 16) / 512.0,
            "y_offset": operands[1] & 0xFFFF,
        }
    if op == 0x59:  # ChrAnm0: lip-sync start/stop (already driven by voice)
        return {"anim": operands[0] if operands else 0}
    if op == 0x03:  # BgFadeOff: end the background fade
        return {"fade": operands[0]}
    if op in (0x34, 0x35):  # FiltIn / FiltOut: mode + duration in frames
        return {
            "filter_mode": operands[0] >> 16,
            "frames": (operands[0] & 0xFFFF) + 1,
            "filter_in": op == 0x34,
        }
    if op == 0x45:  # ViewTR: camera transition to a target viewport
        return {
            "view_mode": operands[0],
            "uv0": [operands[1] >> 16, operands[1] & 0xFFFF],
            "uv1": [operands[2] >> 16, operands[2] & 0xFFFF],
            "frames": operands[3] & 0xFFFF,
        }
    if op == 0x15:  # PlusEffect: start/stop an ambient light or rain overlay
        return {
            "effect_type": operands[0] & 0xFF,
            "effect_mode": (operands[0] >> 8) & 0xFF,
            "frames": s16(operands[1]),
            "effect_flag": operands[2],
        }
    if op == 0x16:  # PlusEffect continuation (zero operands)
        return {"effect_continue": True}
    if op == 0x70:  # PlusEffect stop
        return {"effect_stop": operands[0]}
    if op == 0x4D:  # Qua: screen/character shake
        return {
            "qua_mode": operands[0] >> 24,
            "qua_slot": operands[0] & 0xFFFF,
            "qua_x": (operands[1] & 0xFFFF) if len(operands) > 1 else None,
        }
    if op == 0x4C:  # EffQuaSta: start a screen quake
        packed = operands[2] if len(operands) > 2 else 0
        return {
            "qua_mode": (packed >> 16) & 0xFFFF,
            "qua_frames": packed & 0xFFFF,
        }
    if op == 0x5A:  # EffectMMM0: rain or reflection/flare effect
        return {
            "effect_type": (operands[1] & 0xFFFF) if len(operands) > 1 else None,
        }
    if op == 0x54:  # Rrnd: random value / arithmetic for the card game
        packed = operands[1] if len(operands) > 1 else 0
        return {
            "rnd_op": operands[0],
            "rnd_target": (packed >> 16) & 0xFFFF,
            "rnd_value": packed & 0xFFFF,
            "rnd_var": (packed & 0x7FFF) if packed & 0x8000 else None,
        }
    if op == 0x40:  # ChrDspw: sprite cut-in (mode, flags|sprite, x, y, slot)
        return {
            "mode": operands[0],
            "sprite": operands[1] & 0xFFFF,
            "char_flags": operands[1] >> 16,
            "x": s16(operands[2]),
            "y": s16(operands[3]),
            "char_id": operands[4],
        }
    if op == 0x43:  # FadeOut: frames in the high half, mode in the low half
        return {"frames": operands[0] >> 16, "fade_mode": operands[0] & 0xFFFF}
    if op == 0x44:  # FadeIn: duration in frames
        return {"frames": operands[0]}
    if op == 0x50:  # VibMac: shake strength
        return {"strength": operands[0]}
    if op == 0x2E:  # BgDispEx: cg id + two UV rectangles
        return {
            "bg_id": operands[0] & 0xFFFF,
            "bg_flags": operands[0] >> 16,
            "uv0": [operands[1] >> 16, operands[1] & 0xFFFF],
            "uv1": [operands[2] >> 16, operands[2] & 0xFFFF],
        }
    if op == 0x4F:  # CgDsp: full-screen event CG from the same archive
        return {
            "bg_id": operands[0] & 0xFFFF,
            "cg_mode": operands[2] if len(operands) > 2 else None,
        }
    if op == 0x13:  # BgmPlay: id in high half, volume in low half
        return {
            "bgm_id": operands[0] >> 16,
            "volume": operands[0] & 0xFFFF,
        }
    if op == 0x0D:  # XA: text/voice sync setup
        return {
            "xa_channel": operands[0],
            "voice_id": operands[1],
            "rsync_index": operands[1],
        }
    if op == 0x00:  # SentakuWrite: slot (1-based) + choice text pointer
        return {"choice_slot": operands[0], "text_pointer": operands[1]}
    if op == 0x01:  # SentakuDisp: packed selected/count
        return {
            "choice_count": operands[1] >> 16,
            "default_slot": operands[1] & 0xFFFF,
        }
    if op == 0x3B:
        return {"wait_frames": operands[0]}
    if op == 0x08:  # LabelDef
        return {"label_id": operands[0]}
    if op in (0x0B, 0x2C):  # GotoLvl (search from start / forward)
        return {"label_target": operands[0]}
    if op == 0x6F:  # choice dispatch: (slot, target label)
        return {"branch_slot": operands[0], "label_target": operands[1]}
    if op == 0x0A:  # HensuuSet: (var << 16 | value), operation
        return {
            "var_index": (operands[0] >> 16) & 0x7FFF,
            "var_value": operands[0] & 0xFFFF,
            "var_op": operands[1],
        }
    if op == 0x32:  # Jnequ: if var != value, jump to label
        return {
            "var_index": (operands[0] >> 16) & 0x7FFF,
            "var_value": operands[0] & 0xFFFF,
            "label_target": operands[1],
        }
    if op == 0x48:  # JEqu: compare two script operands, jump if equal
        packed = operands[1]
        low = packed & 0xFFFF
        return {
            "mode": operands[0],
            "var_a": (packed >> 16) & 0x7FFF,
            "operand_b": low,
            "var_b": (low & 0x7FFF) if low & 0x8000 else None,
            "label_target": operands[2],
        }
    if op == 0x55:  # Jlbig: jump if one operand is smaller than the other
        packed = operands[1]
        low = packed & 0xFFFF
        return {
            "mode": operands[0],
            "var_a": (packed >> 16) & 0x7FFF,
            "operand_b": low,
            "var_b": (low & 0x7FFF) if low & 0x8000 else None,
            "label_target": operands[2],
        }
    if op == 0x30:  # IfMmm: loop counter; handled in collapsed loops
        return {
            "var_index": operands[0],
            "var_value": operands[1],
            "label_target": operands[2] if operands[2] != 0xFFFFFFFF else None,
        }
    if op in (0x6E, 0x71):  # IfNotZero / IfZero: (var << 16 | label), fallback
        return {
            "var_index": operands[0] >> 16,
            "label_target": operands[0] & 0xFFFF,
            "label_fallback": operands[1],
        }
    if op in (0x43, 0x44):
        return {"params": list(operands)}
    if op in (0x51, 0x52, 0x53):
        return {"voice": operands[0] if operands else None}
    return {}


def decode_overlay(
    data: bytes,
    start: int,
    end: int | None,
    scene: str,
    source: str,
    elf=None,  # type: ignore[no-untyped-def]
) -> dict[str, Any]:
    if end is None:
        end = len(data) & ~3
    start = max(0, min(start, len(data))) & ~3
    end = max(start, min(end, len(data))) & ~3

    nodes: list[dict[str, Any]] = []
    text: list[str] = []

    pos = start
    while pos + 4 <= end:
        word = read_word(data, pos)

        if is_opcode(word):
            op = word - OPCODE_BASE
            length = command_length(data, pos, op)
            if length is None:
                raise ValueError(
                    f"unknown opcode 0x{op:02x} at 0x{pos:x} (add it to OPCODE_LENGTHS)"
                )
            operands = [read_word(data, pos + 4 * i) for i in range(1, length)]
            node: dict[str, Any] = {
                "kind": "command",
                "op": op,
                "op_name": OPCODE_NAMES.get(op),
                "offset": f"0x{pos:x}",
                "operands": operands,
            }
            node.update(operand_semantics(op, operands))
            if op == 0x00 and len(operands) >= 2:
                node["choice_text"] = resolve_pointer(data, operands[1], elf)
            nodes.append(node)
            pos += 4 * length
            continue

        if is_pointer(word):
            if pos + 4 * TEXT_RECORD_WORDS > end:
                break
            fields = [read_word(data, pos + 4 * i) for i in range(TEXT_RECORD_WORDS)]
            pointer, unknown_a, unknown_b, index = fields
            line = resolve_pointer(data, pointer, elf)
            if line is not None:
                text.append(line)
            nodes.append(
                {
                    "kind": "text",
                    "offset": f"0x{pos:x}",
                    "pointer": f"0x{pointer:08x}",
                    "index": index,
                    "flags": [unknown_a, unknown_b],
                    "text": line,
                }
            )
            pos += 4 * TEXT_RECORD_WORDS
            continue

        # A zero or other small word is not part of the command stream: a string
        # pool begins here.  Code can resume after the pool at a later label
        # definition (labels are valid entry points and gotos scan past pools).
        resume = None
        p = pos + 4
        while p + 4 <= end:
            if is_opcode(read_word(data, p)) and looks_like_code(data, p, end):
                resume = p
                break
            p += 4
        if resume is None:
            break
        pos = resume

    commands = [n for n in nodes if n["kind"] == "command"]
    return {
        "scene": scene,
        "source": source,
        "overlay_base": f"0x{OVERLAY_BASE:x}",
        "start": f"0x{start:x}",
        "end": f"0x{end:x}",
        "stop": f"0x{pos:x}",
        "nodes": nodes,
        "commands": commands,
        "text": text,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", type=Path, required=True, help="OLM overlay file, e.g. work/iso/OLM/O1")
    parser.add_argument("--start", type=lambda x: int(x, 0), default=0, help="file offset of first word in scr_adr")
    parser.add_argument("--end", type=lambda x: int(x, 0), default=None, help="exclusive file offset end; default EOF")
    parser.add_argument("--scene", default="scene", help="scene name for JSON IR")
    parser.add_argument("--elf", type=Path, help="SLPS_251.92, required for --program/--block")
    parser.add_argument("--program", type=int, help="script program 0..3")
    parser.add_argument("--block", type=int, help="script block 0..17")
    parser.add_argument("--out", type=Path, required=True, help="output JSON path")
    args = parser.parse_args()

    data = args.overlay.read_bytes()
    elf = None
    if args.elf is not None:
        from elf import ELF32

        elf = ELF32(args.elf)
    start, end = args.start, args.end
    if args.program is not None and args.block is not None:
        if elf is None:
            parser.error("--program/--block require --elf")

        table = struct.unpack("<144I", elf.read_vaddr(MEMORIES_SADR, 144 * 4))
        blocks = table[args.program * PROGRAM_BLOCKS : (args.program + 1) * PROGRAM_BLOCKS]
        start = blocks[args.block] - OVERLAY_BASE
        end = (
            blocks[args.block + 1] - OVERLAY_BASE
            if args.block + 1 < PROGRAM_BLOCKS
            else start + 0x10000
        )
    ir = decode_overlay(
        data=data,
        start=start,
        end=end,
        scene=args.scene,
        source=str(args.overlay),
        elf=elf,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(ir, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n_cmd = len(ir["commands"])
    n_txt = sum(1 for n in ir["nodes"] if n["kind"] == "text")
    print(f"wrote {args.out} ({n_cmd} commands, {n_txt} text records, stop={ir['stop']})")


if __name__ == "__main__":
    main()
