"""Extract voice lines (CD-XA ADPCM) from the packed ``A980`` archives.

``oscrXA`` (opcode 0x0d) passes its second operand straight to ``CDXA_Play2``.
That function maps ``voice_id >> 16`` to one of four packed files (``A980`` ..
``A983``) and ``voice_id & 0xffff`` to an offset table entry in ``TBL_A980``.
Each entry is a 2048-byte sector offset; the target sector starts with a
0x20-byte header whose second u32 is the length in sectors, followed by
continuous CD-XA ADPCM frames (16 bytes, 28 samples).

This tool decodes the frames (22050 Hz mono) and writes OGG/WAV plus a manifest.
It ships no game data.

Example:
    python tools/voice_extract.py --iso MyMerryMay_EN.iso --elf work/iso/SLPS_251.92 \
        --scenes-dir work/scenes --out work/converted/voice
"""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

from elf import ELF32
from iso9660 import ISO9660

TBL_A980 = 0x2D0C20
SPECIAL = {0x2B64, 0x2B65, 0x2B66}
F0 = [0, 60, 115, 98, 122]
F1 = [0, 0, -52, -55, -60]
FFMPEG = "ffmpeg"


def load_groups(elf: ELF32) -> list[tuple[int, int]]:
    groups = []
    for g in range(4):
        _magic, _z, table_ptr, _extra = struct.unpack("<4I", elf.read_vaddr(TBL_A980 + g * 16, 16))
        groups.append((table_ptr, _extra))
    return groups


def decode_xa(data: bytes) -> list[int]:
    out: list[int] = []
    old = older = 0
    for p in range(0, len(data) - 15, 16):
        hdr = data[p]
        shift = hdr & 0x0F
        filt = (hdr >> 4) & 0x0F
        if filt > 4:
            filt = 0
        f0, f1 = F0[filt], F1[filt]
        for i in range(28):
            b = data[p + 2 + i // 2]
            nib = (b >> 4) if (i & 1) else (b & 0x0F)
            s = nib if nib < 8 else nib - 16
            sample = (s << 12) >> shift
            sample += (old * f0 + older * f1 + 32) >> 6
            sample = max(-32768, min(32767, sample))
            older, old = old, sample
            out.append(sample)
    return out


def write_wav(path: Path, samples: list[int], rate: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def to_ogg(wav: Path, ogg: Path) -> bool:
    exe = shutil.which(FFMPEG)
    if not exe:
        return False
    try:
        subprocess.run(
            [exe, "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "libvorbis", "-q:a", "3", str(ogg)],
            check=True,
        )
        return True
    except Exception:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/voice"))
    parser.add_argument("--scenes-dir", type=Path, help="collect voice ids referenced by scene JSONs")
    parser.add_argument("--ids", type=int, nargs="*")
    parser.add_argument("--rate", type=int, default=44100)
    parser.add_argument("--format", choices=["ogg", "wav"], default="ogg")
    parser.add_argument("--merge", action="store_true", help="merge into an existing manifest")
    args = parser.parse_args()

    if args.format == "ogg" and shutil.which(FFMPEG) is None:
        raise SystemExit(
            f"{FFMPEG} was not found in PATH. Add it to PATH, or rerun with --format wav."
        )

    elf = ELF32(args.elf)
    groups = load_groups(elf)
    args.out.mkdir(parents=True, exist_ok=True)

    ids = args.ids
    if args.scenes_dir:
        used: set[int] = set()
        for path in args.scenes_dir.glob("*.json"):
            ir = json.loads(path.read_text(encoding="utf-8"))
            for node in ir.get("nodes", []):
                if node.get("kind") == "command" and node.get("op") == 0x0D:
                    used.add(node["operands"][1])
        ids = sorted(used)
    if not ids:
        raise SystemExit("no voice ids (use --ids or --scenes-dir)")
    ids = [i for i in ids if i not in SPECIAL]
    manifest: dict[str, dict] = {}
    if args.merge and (args.out / "manifest.json").exists():
        manifest = json.loads((args.out / "manifest.json").read_text(encoding="utf-8"))
    if args.merge and manifest:
        ids = [i for i in ids if str(i) not in manifest]

    with ISO9660(args.iso) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        files = {}
        for g in range(4):
            name = f"A980\\A98{g}.".upper()
            if name in entries:
                files[g] = entries[name]

        ok = failed = 0
        for vid in ids:
            g = vid >> 16
            idx = vid & 0xFFFF
            if g not in files or g >= len(groups):
                continue
            table_ptr, _extra = groups[g]
            try:
                offset = struct.unpack("<I", elf.read_vaddr(table_ptr + idx * 4, 4))[0]
            except KeyError:
                failed += 1
                continue
            entry = files[g]
            if offset * 2048 + 0x20 > entry.size:
                continue
            header = iso.read_file(entry, offset * 2048, 0x20)
            if header[:4] != b"\xb3\x0e\x00\x00":
                failed += 1
                continue
            sectors = struct.unpack("<I", header[4:8])[0]
            if sectors == 0:
                continue
            blob = iso.read_file(entry, offset * 2048, sectors * 2048)
            pcm = decode_xa(blob[0x20:])
            if not pcm:
                failed += 1
                continue
            wav = args.out / f"v{vid:05d}.wav"
            write_wav(wav, pcm, args.rate)
            if args.format == "ogg":
                ogg = args.out / f"v{vid:05d}.ogg"
                if to_ogg(wav, ogg):
                    wav.unlink(missing_ok=True)
                    outfile = ogg.name
                else:
                    outfile = wav.name
            else:
                outfile = wav.name
            manifest[str(vid)] = {
                "file": outfile,
                "samples": len(pcm),
                "duration": round(len(pcm) / args.rate, 3),
            }
            ok += 1

    (args.out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"wrote {ok} voices to {args.out} ({failed} failures)")


if __name__ == "__main__":
    main()
