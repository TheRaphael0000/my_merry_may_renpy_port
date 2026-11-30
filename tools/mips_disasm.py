"""Disassemble one function from the PS2 ELF with relocation annotations.

This is a small analysis helper, not a port runtime dependency. It applies
R_MIPS_32/16/LUI/JAL relocations to the copied code bytes and rewrites the
R5900 ``sd`` opcode (0x1f) to standard MIPS64 ``sd`` (0x3f) so capstone can
print it.
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

from capstone import CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS64, Cs

from elf import ELF32


def disasm(elf: ELF32, name: str) -> str:
    sym = next((s for s in elf.symbols() if s.name == name and s.kind == "func"), None)
    if sym is None or sym.size == 0:
        raise ValueError(f"function {name!r} not found or has no size")

    section = next((s for s in elf.sections if s.addr and s.addr <= sym.value < s.addr + s.size), None)
    if section is None:
        raise ValueError(f"no section covers {name}")

    relocs: dict[int, tuple[int, object]] = {}
    symbols = list(elf.symbols())
    for rel in (s for s in elf.sections if s.type == 9):
        for off in range(rel.offset, rel.offset + rel.size, 8):
            target, info = struct.unpack_from("<II", elf.data, off)
            index, kind = info >> 8, info & 0xFF
            if index < len(symbols):
                relocs[target] = (kind, symbols[index])

    start, size = sym.value, sym.size
    base = section.offset + start - section.addr
    code = bytearray(elf.data[base : base + size])

    def patch(addr: int, kind: int, value: int) -> None:
        off = addr - start
        word = struct.unpack_from("<I", code, off)[0]
        if kind == 2:
            word = value & 0xFFFFFFFF
        elif kind == 4:
            word = (word & 0xFC000000) | ((value >> 2) & 0x03FFFFFF)
        elif kind == 5:
            word = (word & 0xFFFF0000) | ((value >> 16) & 0xFFFF)
        elif kind == 6:
            word = (word & 0xFFFF0000) | (value & 0xFFFF)
        struct.pack_into("<I", code, off, word)

    for addr, (kind, symbol) in relocs.items():
        if start <= addr < start + size:
            patch(addr, kind, symbol.value)  # type: ignore[attr-defined]

    for off in range(0, len(code), 4):
        word = struct.unpack_from("<I", code, off)[0]
        if word >> 26 == 0x1F:  # R5900 store doubleword -> standard MIPS64 sd
            struct.pack_into("<I", code, off, (word & 0x03FFFFFF) | (0x3F << 26))

    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS64 | CS_MODE_LITTLE_ENDIAN)
    md.skipdata = True
    lines = []
    for ins in md.disasm(bytes(code), start):
        note = ""
        if ins.address in relocs:
            kind, symbol = relocs[ins.address]
            note = f"  <r{kind} {symbol.name} {symbol.value:#x}>"  # type: ignore[attr-defined]
        lines.append(f"{ins.address:08x}: {ins.mnemonic:10} {ins.op_str:38}{note}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--function", required=True)
    args = parser.parse_args()
    print(disasm(ELF32(args.elf), args.function))


if __name__ == "__main__":
    main()
