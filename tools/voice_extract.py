"""Extract voice lines (CD-XA ADPCM) from the packed ``A980`` archives.

``oscrXA`` (opcode 0x0d) passes its second operand straight to ``CDXA_Play2``.
That function maps ``voice_id >> 16`` to one of four packed files (``A980`` ..
``A983``) and ``voice_id & 0xffff`` to an offset table entry in ``TBL_A980``.
Each entry is a 2048-byte sector offset; the target sector starts with a
0x20-byte header whose second u32 is the length in sectors, followed by
continuous CD-XA ADPCM frames (16 bytes, 28 samples).

This tool decodes the frames (22050 Hz mono) and writes OGG/WAV plus a manifest.
It ships no game data.

Decoding is CPU-bound pure Python and OGG encoding used to cost one ``ffmpeg``
process per line, so the work runs in a process pool and the encoder is fed in
batches: ``--jobs`` sets the number of workers (default: all CPU cores).

Example:
    python tools/voice_extract.py --iso MyMerryMay_EN.iso --elf work/iso/SLPS_251.92 \
        --scenes-dir work/scenes --out work/converted/voice
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import struct
import subprocess
import sys
import wave
from array import array
from pathlib import Path

from elf import ELF32
from iso9660 import Entry, ISO9660

TBL_A980 = 0x2D0C20
SPECIAL = {0x2B64, 0x2B65, 0x2B66}
F0 = [0, 60, 115, 98, 122]
F1 = [0, 0, -52, -55, -60]
FFMPEG = "ffmpeg"
OGG_QUALITY = "3"
BATCH_SIZE = 32

# Populated in each worker (or in the main process when --jobs is 1).
_ISO: ISO9660 | None = None
_FILES: dict[int, Entry] = {}
_OFFSETS: dict[int, tuple[int, int]] = {}
_OUT: Path | None = None
_RATE = 44100


def load_groups(elf: ELF32) -> list[tuple[int, int]]:
    groups = []
    for g in range(4):
        _magic, _z, table_ptr, _extra = struct.unpack("<4I", elf.read_vaddr(TBL_A980 + g * 16, 16))
        groups.append((table_ptr, _extra))
    return groups


def decode_xa(data: bytes) -> list[int]:
    out: list[int] = []
    append = out.append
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
            if sample > 32767:
                sample = 32767
            elif sample < -32768:
                sample = -32768
            older, old = old, sample
            append(sample)
    return out


def write_wav(path: Path, samples: list[int], rate: int) -> None:
    pcm = array("h", samples)
    if sys.byteorder == "big":
        pcm.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def to_ogg(wav: Path, ogg: Path) -> bool:
    exe = shutil.which(FFMPEG)
    if not exe:
        return False
    try:
        subprocess.run(
            [
                exe,
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(wav),
                "-c:a",
                "libvorbis",
                "-q:a",
                OGG_QUALITY,
                str(ogg),
            ],
            check=True,
        )
        return True
    except Exception:
        return False


def to_ogg_batch(pairs: list[tuple[Path, Path]]) -> list[bool]:
    """Encode many WAVs with one ``ffmpeg`` process.

    ``ffmpeg`` can take any number of inputs and map each one to its own
    output, which removes the process-launch cost that dominated batch voice
    extraction.  If the combined run fails (bad line, long command line), fall
    back to encoding the files one at a time.
    """
    if not pairs:
        return []
    exe = shutil.which(FFMPEG)
    if not exe:
        return [False] * len(pairs)
    cmd: list[str] = [exe, "-y", "-loglevel", "error"]
    for wav, _ogg in pairs:
        cmd += ["-i", str(wav)]
    for i, (_wav, ogg) in enumerate(pairs):
        cmd += ["-map", f"{i}:a", "-c:a", "libvorbis", "-q:a", OGG_QUALITY, str(ogg)]
    try:
        subprocess.run(cmd, check=True)
        return [True] * len(pairs)
    except Exception:
        return [to_ogg(wav, ogg) for wav, ogg in pairs]


def _setup(
    iso: ISO9660,
    files: dict[int, Entry],
    offsets: dict[int, tuple[int, int]],
    out: str | Path,
    rate: int,
) -> None:
    global _ISO, _FILES, _OFFSETS, _OUT, _RATE
    _ISO = iso
    _FILES = files
    _OFFSETS = offsets
    _OUT = Path(out)
    _RATE = rate


def _init_worker(
    iso_path: str,
    files: dict[int, Entry],
    offsets: dict[int, tuple[int, int]],
    out: str,
    rate: int,
) -> None:
    _setup(ISO9660(iso_path), files, offsets, out, rate)


def _extract_voice(vid: int) -> tuple[int, int, float] | None:
    """Decode one voice to ``v<id>.wav``; return ``(id, samples, duration)``."""
    assert _ISO is not None and _OUT is not None
    offset_info = _OFFSETS.get(vid)
    if offset_info is None:
        return None
    group, offset = offset_info
    entry = _FILES.get(group)
    if entry is None or offset * 2048 + 0x20 > entry.size:
        return None
    header = _ISO.read_file(entry, offset * 2048, 0x20)
    if header[:4] != b"\xb3\x0e\x00\x00":
        return None
    sectors = struct.unpack("<I", header[4:8])[0]
    if sectors == 0:
        return None
    blob = _ISO.read_file(entry, offset * 2048, sectors * 2048)
    pcm = decode_xa(blob[0x20:])
    if not pcm:
        return None
    write_wav(_OUT / f"v{vid:05d}.wav", pcm, _RATE)
    return vid, len(pcm), round(len(pcm) / _RATE, 3)


def collect_ids(iso: ISO9660, elf: ELF32, groups: list[tuple[int, int]], ids: list[int]):
    """Map each voice id to ``(group, sector offset)``; drop unusable ids."""
    entries = {e.path.upper(): e for e in iso.list_files()}
    files = {
        g: entries[f"A980\\A98{g}.".upper()]
        for g in range(4)
        if f"A980\\A98{g}.".upper() in entries
    }
    offsets: dict[int, tuple[int, int]] = {}
    for vid in ids:
        g, idx = vid >> 16, vid & 0xFFFF
        if g not in files or g >= len(groups):
            continue
        table_ptr, _extra = groups[g]
        try:
            offset = struct.unpack("<I", elf.read_vaddr(table_ptr + idx * 4, 4))[0]
        except KeyError:
            continue
        if offset * 2048 + 0x20 > files[g].size:
            continue
        offsets[vid] = (g, offset)
    return files, offsets


def encode_voices(
    pairs: list[tuple[Path, Path]], jobs: int
) -> list[bool]:
    """Encode WAVs to OGG in batches, several batches at a time."""
    batches = [pairs[i : i + BATCH_SIZE] for i in range(0, len(pairs), BATCH_SIZE)]
    workers = max(1, min(jobs, len(batches)))
    results: list[bool] = []
    if workers == 1:
        for batch in batches:
            results.extend(to_ogg_batch(batch))
        return results
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(to_ogg_batch, batch) for batch in batches]
        for future in futures:
            results.extend(future.result())
    return results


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
    parser.add_argument(
        "--jobs",
        type=int,
        default=os.cpu_count() or 1,
        help="parallel workers (default: all CPU cores; 1 = sequential)",
    )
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
    if manifest:
        ids = [
            i
            for i in ids
            if str(i) not in manifest or not (args.out / manifest[str(i)]["file"]).exists()
        ]

    with ISO9660(args.iso) as iso:
        files, offsets = collect_ids(iso, elf, groups, ids)
        missing = len(ids) - len(offsets)
        pairs: list[tuple[int, int, float]] = []

        jobs = max(1, args.jobs)
        if jobs == 1 or len(offsets) < 8:
            _setup(iso, files, offsets, args.out, args.rate)
            for i, vid in enumerate(offsets, 1):
                result = _extract_voice(vid)
                if result is not None:
                    pairs.append(result)
                if i % 250 == 0 or i == len(offsets):
                    print(f"  decoded {i}/{len(offsets)} voices", flush=True)
        else:
            done = 0
            with concurrent.futures.ProcessPoolExecutor(
                max_workers=min(jobs, len(offsets)),
                initializer=_init_worker,
                initargs=(str(args.iso), files, offsets, str(args.out), args.rate),
            ) as pool:
                for result in pool.map(_extract_voice, offsets, chunksize=8):
                    done += 1
                    if result is not None:
                        pairs.append(result)
                    if done % 250 == 0 or done == len(offsets):
                        print(f"  decoded {done}/{len(offsets)} voices", flush=True)

    # Encoder input: one (wav, ogg) pair per decoded voice.
    wav_pairs = [(args.out / f"v{vid:05d}.wav", args.out / f"v{vid:05d}.ogg") for vid, _n, _d in pairs]
    failures = missing
    if args.format == "ogg":
        converted = encode_voices(wav_pairs, jobs)
        for (wav, ogg), ok in zip(wav_pairs, converted):
            if ok:
                wav.unlink(missing_ok=True)
            else:
                failures += 1
    for vid, samples, duration in sorted(pairs):
        ogg = args.out / f"v{vid:05d}.ogg"
        wav = args.out / f"v{vid:05d}.wav"
        if args.format == "ogg" and ogg.exists():
            outfile = ogg.name
        else:
            outfile = wav.name
        manifest[str(vid)] = {
            "file": outfile,
            "samples": samples,
            "duration": duration,
        }

    (args.out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        f"wrote {len(pairs)} voices to {args.out} "
        f"({failures} unusable ids, {len(ids) - len(pairs)} skipped)"
    )


if __name__ == "__main__":
    main()
