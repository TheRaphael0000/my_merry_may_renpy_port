"""Inventory a PS2 ISO: path, size, detected format and a header preview."""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from iso9660 import ISO9660


def _iecs_chunks(head: bytes) -> str:
    chunks: list[str] = []
    pos = 0
    while pos + 12 <= len(head):
        if head[pos : pos + 4] != b"IECS":
            break
        tag = head[pos + 4 : pos + 8][::-1].decode("latin1")
        chunks.append(tag)
        size = int.from_bytes(head[pos + 8 : pos + 12], "little")
        if size < 12:
            break
        pos += (size + 15) & ~15
    return ",".join(chunks)


def sniff(head: bytes, size: int, name: str) -> tuple[str, str]:
    if name.upper() == "SYSTEM.CNF":
        return "text", "PS2 boot config"
    if head.startswith(b"\x7fELF"):
        return "elf", "MIPS ELF executable"
    if head[:4].startswith(b"MWo3") or head[:4] == b"MWo\x33":
        return "movie", "Sony MWo3 movie container"
    if head.startswith(b"\x00\x00\x01\xba"):
        return "mpeg2ps", "MPEG-2 program stream"
    if head.startswith(b"IECS"):
        return "iecs", f"SCEI sequenced audio; chunks: {_iecs_chunks(head)}"
    if b"TIM2" in head[:24]:
        return "tim2", "PS2 TIM2 texture"
    if b"ogdt" in head[:24]:
        return "ogdt", "KID OGDT image"
    if head[:4] == b"LNK4":
        return "lnk4", "KID LNK archive"
    if head[:4] == b"AFS\0":
        return "afs", "CRI AFS archive"
    if head.startswith(b"CDDA"):
        return "cdda", "PS2 CD audio track container"
    return "unknown", head[:16].hex(" ")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    stats: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    with ISO9660(args.iso) as iso, args.out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["path", "size", "kind", "detail", "head_hex"])
        for entry in iso.list_files():
            head = iso.head(entry, 160)
            kind, detail = sniff(head, entry.size, entry.path.rsplit("\\", 1)[-1])
            writer.writerow(
                [entry.path, entry.size, kind, detail, head[:32].hex(" ")]
            )
            folder = entry.path.rsplit("\\", 1)[0] if "\\" in entry.path else "(root)"
            stats[folder]["files"] += 1
            stats[folder]["bytes"] += entry.size
            stats[folder][kind] += 1

    print(f"Wrote {args.out}")
    print(f"{'folder':<10} {'files':>6} {'bytes':>15}  formats")
    for folder in sorted(stats):
        s = stats[folder]
        formats = ", ".join(
            f"{k}={v}" for k, v in sorted(s.items()) if k not in ("files", "bytes")
        )
        print(f"{folder:<10} {s['files']:>6} {s['bytes']:>15,}  {formats}")


if __name__ == "__main__":
    main()
