"""Extract files from the PS2 ISO, optionally filtered by folder prefix."""

from __future__ import annotations

import argparse
from pathlib import Path

from iso9660 import ISO9660


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--prefix",
        action="append",
        default=[],
        help="only extract paths starting with this folder name (repeatable)",
    )
    parser.add_argument(
        "--name",
        action="append",
        default=[],
        help="only extract this exact disc path (repeatable)",
    )
    parser.add_argument(
        "--max-size",
        type=int,
        help="skip files larger than this many bytes",
    )
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    count = 0
    total = 0
    with ISO9660(args.iso) as iso:
        for entry in iso.list_files():
            if args.max_size is not None and entry.size > args.max_size:
                continue
            wanted = entry.path in args.name
            if not wanted and args.prefix:
                wanted = any(
                    entry.path.startswith(p + "\\") for p in args.prefix
                )
            if not wanted:
                continue
            target = args.out / entry.path.replace("\\", "/")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("wb") as dst:
                remaining = entry.size
                pos = 0
                while remaining:
                    chunk = iso.read_file(entry, pos, min(1 << 20, remaining))
                    if not chunk:
                        raise OSError(f"short read for {entry.path}")
                    dst.write(chunk)
                    pos += len(chunk)
                    remaining -= len(chunk)
            count += 1
            total += entry.size
    print(f"Extracted {count} files ({total:,} bytes) to {args.out}")


if __name__ == "__main__":
    main()
