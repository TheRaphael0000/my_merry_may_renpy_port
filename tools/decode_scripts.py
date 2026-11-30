"""Decode KID/KID PS2 OLM script arrays into a small JSON IR.

This first-pass decoder is intentionally conservative. It finds 32-bit opcodes
(`0xF0000000..0xF0000071`), preserves raw operand words, and separately resolves
operands that point at NUL-terminated text. Unknown opcodes and raw operands are
kept rather than dropped.

Example:
    python tools/decode_scripts.py \
        --overlay work/iso/OLM/O1 \
        --start 0x4680 \
        --end 0x9ce0 \
        --scene sc0101 \
        --out work/sc0101.json
"""

from __future__ import annotations

import argparse
import json
import re
import struct
from pathlib import Path
from typing import Any

OVERLAY_BASE = 0x4D3600
OPCODE_BASE = 0xF0000000
OPCODE_COUNT = 0x72  # 114 entries in oscrExeCommand table

PRINTABLE_RE = re.compile(rb"[ -~]{1,}")


def is_opcode(word: int) -> bool:
    return OPCODE_BASE <= word < OPCODE_BASE + OPCODE_COUNT


def opcode_name(word: int) -> int:
    return word - OPCODE_BASE


def read_word(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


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
    # PS2 KID script strings in this build are ASCII/UTF-8-compatible English.
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not text:
        return None
    # Require at least one printable character and no control bytes except escapes
    # used by the original text renderer (\k, \p, \n are kept as literal backslash
    # sequences in the data, so they do not count as control bytes here).
    if not any(ch.isprintable() or ch.isspace() for ch in text):
        return None
    return text


def resolve_pointer(data: bytes, word: int) -> str | None:
    if not (OVERLAY_BASE <= word < OVERLAY_BASE + len(data)):
        return None
    return read_cstring(data, word - OVERLAY_BASE)


def extract_text(data: bytes, raws: list[int]) -> list[str]:
    """Return de-duplicated text strings referenced by raw operand words."""
    out: list[str] = []
    for word in raws:
        text = resolve_pointer(data, word)
        if text is None:
            continue
        # Dialogue in this build uses \k wait-click and \p page markers. Keep all
        # strings containing those markers; filter out pure asset-name operands.
        if "\\k" in text or "\\p" in text:
            if text not in out:
                out.append(text)
    return out


def decode_overlay(
    data: bytes,
    start: int,
    end: int | None,
    scene: str,
    source: str,
) -> dict[str, Any]:
    if end is None:
        end = len(data) & ~3
    start = max(0, min(start, len(data)))
    end = max(start, min(end, len(data)))
    start &= ~3
    end &= ~3

    # Word stream in [start, end).
    words = [read_word(data, off) for off in range(start, end, 4)]
    op_positions = [i for i, w in enumerate(words) if is_opcode(w)]

    commands: list[dict[str, Any]] = []
    text: list[str] = []

    for idx, pos in enumerate(op_positions):
        word = words[pos]
        next_pos = op_positions[idx + 1] if idx + 1 < len(op_positions) else len(words)
        raws = words[pos + 1 : next_pos]
        source_offset = start + pos * 4
        raw_hex = [f"0x{w:08x}" for w in raws]
        cmd_text = extract_text(data, raws)

        commands.append(
            {
                "op": opcode_name(word),
                "op_name": None,  # filled by caller if opcode table is supplied
                "word": f"0x{word:08x}",
                "source_offset": f"0x{source_offset:x}",
                "scr_word_index": pos,
                "raw": raw_hex,
                "text": cmd_text,
            }
        )

        for item in cmd_text:
            if item not in text:
                text.append(item)

    return {
        "scene": scene,
        "source": source,
        "overlay_base": f"0x{OVERLAY_BASE:x}",
        "start": f"0x{start:x}",
        "end": f"0x{end:x}",
        "commands": commands,
        "text": text,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", type=Path, required=True, help="OLM overlay file, e.g. work/iso/OLM/O1")
    parser.add_argument("--start", type=lambda x: int(x, 0), default=0, help="file offset of first word in scr_adr")
    parser.add_argument("--end", type=lambda x: int(x, 0), default=None, help="exclusive file offset end; default EOF")
    parser.add_argument("--scene", default="scene", help="scene name for JSON IR")
    parser.add_argument("--out", type=Path, required=True, help="output JSON path")
    args = parser.parse_args()

    data = args.overlay.read_bytes()
    ir = decode_overlay(
        data=data,
        start=args.start,
        end=args.end,
        scene=args.scene,
        source=str(args.overlay),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(ir, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({len(ir['commands'])} commands, {len(ir['text'])} text strings)")


if __name__ == "__main__":
    main()
