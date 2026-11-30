"""Minimal read-only ISO9660 reader for the PS2 disc.

Only the Primary Volume Descriptor is used; the disc uses plain 8.3 uppercase
names and has no Rock Ridge extensions.  Reading extents directly from the ISO
is much faster and quieter than shelling out to 7-Zip for every file.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

SECTOR_SIZE = 2048
PVD_SECTOR = 16


def _u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 2], "little")


def _u32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 4], "little")


@dataclass(frozen=True)
class Entry:
    path: str
    lba: int
    size: int
    is_dir: bool

    @property
    def offset(self) -> int:
        return self.lba * SECTOR_SIZE


class ISO9660:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._file = self.path.open("rb")
        self._file.seek(PVD_SECTOR * SECTOR_SIZE)
        pvd = self._file.read(SECTOR_SIZE)
        if pvd[1:6] != b"CD001" or pvd[0] != 1:
            raise ValueError(f"{self.path}: no ISO9660 primary volume descriptor")
        self.volume_id = pvd[40:72].decode("ascii", "replace").strip()
        self.block_size = _u16(pvd, 128)
        if self.block_size != SECTOR_SIZE:
            raise ValueError(f"unsupported logical block size {self.block_size}")
        self.volume_space_size = _u32(pvd, 80)
        self.root = self._parse_record(pvd, 156, "")

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> "ISO9660":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _parse_record(self, data: bytes, offset: int, parent: str) -> Entry:
        length = data[offset]
        if length < 34:
            raise ValueError(f"bad directory record length {length}")
        rec = data[offset : offset + length]
        lba = _u32(rec, 2)
        size = _u32(rec, 10)
        is_dir = bool(rec[25] & 0x02)
        name_len = rec[32]
        raw = rec[33 : 33 + name_len]
        # Strip the ISO9660 ';1' file-version suffix.
        name = raw.split(b";", 1)[0].decode("ascii", "replace")
        if name in ("\x00", "\x01"):
            name = ""
        path = f"{parent}\\{name}" if parent and name else name
        return Entry(path=path, lba=lba, size=size, is_dir=is_dir)

    def _read_extent(self, lba: int, size: int) -> bytes:
        self._file.seek(lba * self.block_size)
        return self._file.read(size)

    def list_entries(self) -> Iterator[Entry]:
        """Yield every file and directory entry, depth first."""
        stack = [self.root]
        while stack:
            node = stack.pop()
            yield node
            if not node.is_dir:
                continue
            data = self._read_extent(node.lba, node.size)
            children: list[Entry] = []
            pos = 0
            while pos < len(data):
                length = data[pos]
                if length == 0:
                    pos = ((pos // self.block_size) + 1) * self.block_size
                    continue
                child = self._parse_record(data, pos, node.path)
                if child.path.rsplit("\\", 1)[-1] not in ("", "\x00", "\x01"):
                    children.append(child)
                pos += length
            stack.extend(reversed(children))

    def list_files(self) -> Iterator[Entry]:
        for entry in self.list_entries():
            if not entry.is_dir:
                yield entry

    def read_file(self, entry: Entry, offset: int = 0, length: int | None = None) -> bytes:
        if length is None:
            length = entry.size - offset
        if length < 0 or offset + length > entry.size:
            raise ValueError(f"read out of range for {entry.path}")
        self._file.seek(entry.offset + offset)
        return self._file.read(length)

    def head(self, entry: Entry, count: int = 96) -> bytes:
        return self.read_file(entry, 0, min(count, entry.size))
