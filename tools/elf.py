"""Minimal ELF32 reader for the PS2 executable (little-endian MIPS)."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

SHT_SYMTAB = 2
SHT_STRTAB = 3


@dataclass(frozen=True)
class Section:
    index: int
    name: str
    type: int
    flags: int
    addr: int
    offset: int
    size: int
    link: int
    entsize: int


@dataclass(frozen=True)
class Symbol:
    name: str
    value: int
    size: int
    info: int
    shndx: int

    @property
    def kind(self) -> str:
        return "func" if self.info & 0x0F == 2 else "object" if self.info & 0x0F == 1 else "other"


class ELF32:
    def __init__(self, path: str | Path) -> None:
        self.data = Path(path).read_bytes()
        d = self.data
        if d[:4] != b"\x7fELF" or d[4] != 1 or d[5] != 1:
            raise ValueError("not a little-endian ELF32 file")
        (
            self.e_type, self.e_machine, self.e_version, self.e_entry,
            self.e_phoff, self.e_shoff, self.e_flags, self.e_ehsize,
            self.e_phentsize, self.e_phnum, self.e_shentsize, self.e_shnum,
            self.e_shstrndx,
        ) = struct.unpack_from("<HHIIIIIHHHHHH", d, 16)

        self.sections = [
            self._section(i) for i in range(self.e_shnum)
        ] if self.e_shnum else []

        shstr = self.sections[self.e_shstrndx]
        names = d[shstr.offset : shstr.offset + shstr.size]
        self.sections = [
            Section(
                s.index, _string(names, s.name), s.type, s.flags, s.addr,
                s.offset, s.size, s.link, s.entsize,
            )
            for s in self.sections
        ]

    def _section(self, index: int) -> Section:
        off = self.e_shoff + index * self.e_shentsize
        name, typ, flags, addr, offset, size, link, _info, _align, entsize = (
            struct.unpack_from("<IIIIIIIIII", self.data, off)
        )
        # ``name`` is a strtab offset until the second pass resolves it below.
        return Section(index, name, typ, flags, addr, offset, size, link, entsize)  # type: ignore[arg-type]

    def symbols(self, section_name: str = ".symtab") -> Iterator[Symbol]:
        sec = next((s for s in self.sections if s.name == section_name), None)
        if sec is None:
            return
        strings_sec = self.sections[sec.link]
        strings = self.data[strings_sec.offset : strings_sec.offset + strings_sec.size]
        step = sec.entsize or 16
        for off in range(sec.offset, sec.offset + sec.size, step):
            name_off, value, size, info, _other, shndx = struct.unpack_from(
                "<IIIBBH", self.data, off
            )
            yield Symbol(_string(strings, name_off), value, size, info, shndx)

    def read_vaddr(self, addr: int, size: int) -> bytes:
        for sec in self.sections:
            if sec.addr and sec.addr <= addr < sec.addr + sec.size:
                off = sec.offset + addr - sec.addr
                return self.data[off : off + size]
        raise KeyError(f"virtual address {addr:#x} is not mapped")


def _string(table: bytes, offset: int) -> str:
    end = table.find(b"\0", offset)
    if end < 0:
        return ""
    return table[offset:end].decode("latin1")
