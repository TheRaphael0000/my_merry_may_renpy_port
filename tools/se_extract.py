#!/usr/bin/env python3
"""Extract the original sound-effect bank (A040/A041/A042) to OGG files.

The game's common SE bank is entry 0 of ``vab_data``: A040 (HD, with the VAG
table), A041 (SQ) and A042 (the VAG sample data).  Menu code starts fixed SEs
with ``SetSE`` (0x8140 for cursor moves, 0x8100 for confirm/select), which are
notes in this bank; this tool just writes every sample so the port can use
them without the PS2 sequencer.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

import iecs
from iso9660 import ISO9660

FFMPEG = "ffmpeg"
HD_FILE = 0x40
SQ_FILE = 0x41
BD_FILE = 0x42


def file_name(number: int) -> str:
    return f"A{number & 0xFFE0:03X}\\A{number:03X}."


def write_wav(path: Path, pcm: np.ndarray, rate: int) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(np.clip(pcm, -32768, 32767).astype(np.int16).tobytes())


def to_ogg(wav: Path, ogg: Path) -> bool:
    exe = shutil.which(FFMPEG)
    if not exe:
        return False
    subprocess.run(
        [exe, "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "libvorbis", "-q:a", "5", str(ogg)],
        check=True,
    )
    return True


def fade_edges(pcm: np.ndarray, rate: int) -> np.ndarray:
    """Short fades so a one-shot starts and ends at zero (no click/pop)."""
    fade_in = min(len(pcm), max(1, round(rate * 0.0015)))
    fade_out = min(len(pcm), max(1, round(rate * 0.005)))
    if fade_in:
        pcm[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    if fade_out:
        pcm[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)
    return pcm


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("work/converted/se"))
    args = parser.parse_args()

    with ISO9660(args.iso) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        names = [file_name(n) for n in (HD_FILE, SQ_FILE, BD_FILE)]
        blobs = [iso.read_file(entries[name.upper()]) for name in names]
    hd, _sq, bd = blobs

    bank = iecs.parse_hd(hd)
    args.out.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}
    for index, vag in enumerate(bank.vags):
        end = vag.end if vag.end is not None else len(bd)
        try:
            pcm, flags = iecs.decode_vag(bd[vag.offset : end])
        except Exception as exc:
            print(f"se {index}: {exc}; skipped")
            continue
        # Drop the end-marker frame, which decodes to a DC block; leaving it in
        # produces an audible pop when the sound stops.
        pcm, _loop_start, _loop_end = iecs.vag_playable(pcm, flags, vag.loop)
        if not len(pcm):
            print(f"se {index}: empty after trimming; skipped")
            continue
        rate = vag.rate or 48000
        pcm = fade_edges(pcm, rate)
        wav = args.out / f"se_{index:02d}.wav"
        write_wav(wav, pcm, rate)
        ogg = args.out / f"se_{index:02d}.ogg"
        if not to_ogg(wav, ogg):
            raise SystemExit("ffmpeg is required to encode the SE bank")
        wav.unlink(missing_ok=True)
        manifest[str(index)] = {
            "file": ogg.name,
            "duration": round(len(pcm) / rate, 3),
            "rate": rate,
        }
        print(f"se {index:02d}: {len(pcm) / rate:.3f}s -> {ogg.name}")

    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Stable names for the menu sounds the port actually uses.  Keeping the
    # bank indices in the generated aliases makes the runtime mapping explicit
    # and avoids index churn if the bank ever changes.
    aliases = {
        "title_start": 0,
        "menu_move": 4,
        "menu_press": 5,
        "pause_open": 6,
        "menu_close": 8,
    }
    for alias, index in aliases.items():
        source = args.out / f"se_{index:02d}.ogg"
        if source.exists():
            shutil.copy2(source, args.out / f"{alias}.ogg")

    print(f"{len(manifest)} sound effects -> {args.out}")


if __name__ == "__main__":
    main()
