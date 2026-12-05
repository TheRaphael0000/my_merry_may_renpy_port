"""Composite character body + mouth frames into ready-to-show PNGs.

``tools/sprite_extract.py`` writes ``body_NNNN_00.png`` (512x512) and
``mouth_NNNN_00.png`` (128x64, two 64x64 frames).  The mouth patch is *not* at a
fixed position: each character/pose has its own mouth location.  This tool finds
the offset per sprite by masked template matching (frame 0 is the closed mouth,
which appears in the body art), overlays both mouth frames and writes
``char_NNNN_<frame>.png`` plus a manifest.

Example:
    python tools/sprite_compose.py --sprites work/converted/sprites --out work/converted/characters
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

MOUTH_FRAME = 64

_SPRITES: Path | None = None
_OUT: Path | None = None


def correlate2d(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """out[y,x] = sum(a[y:y+h, x:x+w] * b)  (valid correlation, via FFT)."""
    h, w = b.shape
    shape = (a.shape[0] + h - 1, a.shape[1] + w - 1)
    fa = np.fft.rfft2(a, shape)
    fb = np.fft.rfft2(b[::-1, ::-1], shape)
    full = np.fft.irfft2(fa * fb, shape)
    return full[h - 1 : a.shape[0], w - 1 : a.shape[1]]


def find_offset(body: Image.Image, mouth: Image.Image) -> tuple[int, int]:
    """Locate the closed-mouth frame inside the body (masked SSD)."""
    b = np.asarray(body.convert("RGB"), dtype=np.float64)
    m = np.asarray(mouth.convert("RGBA"), dtype=np.float64)[:, :MOUTH_FRAME]
    frame, mask = m[:, :, :3], (m[:, :, 3] > 128).astype(np.float64)
    if b.shape[0] < MOUTH_FRAME or b.shape[1] < MOUTH_FRAME:
        return 0, 0
    s_b2 = correlate2d((b ** 2).sum(axis=2), mask)
    s_bt = np.zeros_like(s_b2)
    for c in range(3):
        s_bt += correlate2d(b[:, :, c], frame[:, :, c] * mask)
    score = s_b2 - 2 * s_bt
    y, x = np.unravel_index(np.argmin(score), score.shape)
    return int(x), int(y)


def _setup(sprites: Path, out: Path) -> None:
    global _SPRITES, _OUT
    _SPRITES = sprites
    _OUT = out


def _init_worker(sprites: str, out: str) -> None:
    _setup(Path(sprites), Path(out))


def _compose_one(item: tuple[str, dict]) -> tuple[str, dict | None, int, str | None]:
    """Composite one character; return ``(index, record, frames, error)``."""
    assert _SPRITES is not None and _OUT is not None
    idx, entry = item
    if "body" not in entry or "mouth" not in entry:
        return idx, None, 0, None
    try:
        body = Image.open(_SPRITES / entry["body"]["file"]).convert("RGBA")
        mouth = Image.open(_SPRITES / entry["mouth"]["file"]).convert("RGBA")
        offset = find_offset(body, mouth)
        count = max(1, mouth.width // MOUTH_FRAME)
        files = []
        boxes = []
        for f in range(count):
            frame = mouth.crop((f * MOUTH_FRAME, 0, (f + 1) * MOUTH_FRAME, mouth.height))
            comp = body.copy()
            comp.alpha_composite(frame, offset)
            name = f"char_{int(idx):04d}_{f}.png"
            comp.save(_OUT / name)
            files.append(name)
            box = comp.getchannel("A").getbbox()
            if box:
                boxes.append(box)
        record = {
            "frames": files,
            "width": body.width,
            "height": body.height,
            "offset": list(offset),
            "bbox": [
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes),
            ]
            if boxes
            else [0, 0, body.width, body.height],
        }
        return idx, record, count, None
    except Exception as exc:  # noqa: BLE001 - keep going
        return idx, None, 0, f"{type(exc).__name__}: {exc}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sprites", type=Path, default=Path("work/converted/sprites"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/characters"))
    parser.add_argument(
        "--jobs",
        type=int,
        default=os.cpu_count() or 1,
        help="parallel workers (default: all CPU cores; 1 = sequential)",
    )
    args = parser.parse_args()

    manifest = json.loads((args.sprites / "manifest.json").read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    result: dict[str, dict] = {}
    frames_written = 0
    items = list(manifest.items())
    jobs = max(1, args.jobs)
    failed = 0

    if jobs == 1 or len(items) < 4:
        _setup(args.sprites, args.out)
        for item in items:
            idx, record, frames, error = _compose_one(item)
            if error is not None:
                print(f"sprite {idx}: FAIL {error}")
                failed += 1
                continue
            if record is None:
                continue
            result[idx] = record
            frames_written += frames
    else:
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=min(jobs, len(items)),
            initializer=_init_worker,
            initargs=(str(args.sprites), str(args.out)),
        ) as pool:
            for idx, record, frames, error in pool.map(_compose_one, items, chunksize=4):
                if error is not None:
                    print(f"sprite {idx}: FAIL {error}")
                    failed += 1
                    continue
                if record is None:
                    continue
                result[idx] = record
                frames_written += frames

    (args.out / "manifest.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"composited {len(result)} characters / {frames_written} frames to {args.out} ({failed} failures)")


if __name__ == "__main__":
    main()

