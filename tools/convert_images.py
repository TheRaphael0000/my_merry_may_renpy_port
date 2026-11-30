"""Convert extracted KID PS2 images (CPS + TIM2/ogdt) to PNG."""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

import cps
import ogdt
import tim2

MAGICS = (b"TIM2", b"ogdt")


def find_payloads(raw: bytes) -> list[bytes]:
    """Return every TIM2/ogdt payload in a file (CPS-decompressed if needed)."""
    payloads: list[bytes] = []
    if raw[:4] in MAGICS:
        payloads.append(raw)
        return payloads
    for magic in MAGICS:
        for off in cps.candidate_offsets(raw, magic):
            try:
                payloads.append(cps.decompress(raw[off:]))
            except cps.CPSError:
                continue
    # De-duplicate: a false-positive CPS header can decode the same payload.
    unique: list[bytes] = []
    for payload in payloads:
        if payload not in unique:
            unique.append(payload)
    return unique


def convert_file(path: Path) -> list[tuple[str, object]]:
    result: list[tuple[str, object]] = []
    for index, payload in enumerate(find_payloads(path.read_bytes())):
        if payload[:4] == b"TIM2":
            images = tim2.decode(payload)
        elif payload[:4] == b"ogdt":
            images = ogdt.decode(payload)
        else:
            continue
        for frame_index, image in enumerate(images):
            name = f"{path.parent.name}_{path.stem}_{index:02d}_{frame_index:02d}.png"
            result.append((name, image))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("work/iso"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/images"))
    parser.add_argument("--limit", type=int, help="only convert the first N files")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    converted = 0
    failed = 0
    scanned = 0
    for path in sorted(args.source.rglob("*")):
        if not path.is_file():
            continue
        if args.limit is not None and scanned >= args.limit:
            break
        scanned += 1
        try:
            frames = convert_file(path)
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the run
            print(f"FAIL {path}: {exc}")
            failed += 1
            continue
        if not frames:
            continue
        for name, image in frames:
            image.save(args.out / name)  # type: ignore[union-attr]
            converted += 1
    print(f"Scanned {scanned} files; wrote {converted} PNGs to {args.out} ({failed} failures)")


if __name__ == "__main__":
    main()
