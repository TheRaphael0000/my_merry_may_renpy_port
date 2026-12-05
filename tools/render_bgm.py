"""Render the game's sequenced BGM (Sony CSL HD/SQ/BD) to OGG/WAV.

Every BGM track is a triplet of ISO files (Head, Sequ, Body).  The ELF holds a
``vab_data`` table (``0x2d0c60``) mapping the script's BGM id to the three file
numbers:

    entry = (u16 group, u16 head, u16 sequ, u16 body)

and a file number ``n`` lives in folder ``A%03X`` (``n & 0xFFE0``) as ``A%03X.``.

The renderer in ``tools/iecs.py`` decodes the VAG samples and plays the Sony-MIDI
sequence through the game's own programs, so the result uses the original
instruments and arrangement.  No game data is written here; output goes to
``work/converted/bgm`` and is copied into the (gitignored) game folder by
``build.py``.

Example:
    python tools/render_bgm.py --iso MyMerryMay_EN.iso --elf work/iso/SLPS_251.92 \
        --scenes-dir work/scenes --out work/converted/bgm
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from elf import ELF32
from iecs import Synth, parse_hd, parse_sq
from iso9660 import Entry, ISO9660

FFMPEG = "ffmpeg"

_ISO: ISO9660 | None = None
_ENTRIES: dict[str, Entry] = {}
_OUT: Path | None = None
_RATE = 44100


def load_table(elf: ELF32) -> list[tuple[int, int, int, int]]:
    """Read the ``vab_data`` id -> (group, head, sequ, body) table."""
    symbol = next((s for s in elf.symbols() if s.name == "vab_data"), None)
    if symbol is None or symbol.size < 8:
        raise SystemExit("ELF has no vab_data BGM table")
    raw = elf.read_vaddr(symbol.value, symbol.size)
    count = symbol.size // 8
    return [
        tuple(int.from_bytes(raw[i * 8 + k * 2:i * 8 + k * 2 + 2], "little") for k in range(4))
        for i in range(count)
    ]


def file_name(number: int) -> str:
    return f"A{number & 0xFFE0:03X}\\A{number:03X}."


def master_eq(pcm: np.ndarray, sample_rate: int) -> np.ndarray:
    """Gentle tonal match to the official CD release.

    Measured against the CD (``Spring colors``): the raw synth output is about
    2.5 dB shy in the sub-bass and 3 dB shy above ~2 kHz, so a pair of smooth
    shelves closes most of the gap without changing the arrangement.
    """
    if not len(pcm):
        return pcm

    channels = pcm if pcm.ndim == 2 else pcm[:, None]
    out = np.empty_like(channels, dtype=np.float64)
    freqs = np.fft.rfftfreq(len(channels), 1.0 / sample_rate)
    low = 1.0 + (10 ** (2.5 / 20.0) - 1.0) * np.clip((200.0 - freqs) / 120.0, 0.0, 1.0)
    high = 1.0 + (10 ** (3.0 / 20.0) - 1.0) * np.clip((freqs - 2000.0) / 4000.0, 0.0, 1.0)
    curve = low * high
    for index in range(channels.shape[1]):
        spec = np.fft.rfft(channels[:, index])
        out[:, index] = np.fft.irfft(spec * curve, n=channels.shape[0])
    return out if pcm.ndim == 2 else out[:, 0]


def render_one(hd: bytes, sq: bytes, bd: bytes, sample_rate: int) -> tuple[np.ndarray, dict]:
    bank = parse_hd(hd)
    sequences = parse_sq(sq)
    if not sequences:
        raise ValueError("no sequence found")
    sequence = sequences[0]
    stop = sequence.loop_end_tick or sequence.last_tick
    synth = Synth(bank, bd, sample_rate)
    pcm = master_eq(synth.render(sequence, stop_tick=stop), sample_rate)
    end_seconds = 0.0
    if sequence.loop_end_tick is not None:
        ticks = sequence.ticks_per_quarter
        end_seconds = sequence.loop_end_tick * (sequence.tempo / 1e6) / ticks
    loop_start = None
    if sequence.loop_start_tick is not None:
        loop_start = sequence.loop_start_tick * (sequence.tempo / 1e6) / ticks
    info = {
        "duration": round(len(pcm) / sample_rate, 3),
        "tempo": sequence.tempo,
        "loop_start": round(loop_start, 3) if loop_start is not None else None,
        "loop_end": round(end_seconds, 3) if sequence.loop_end_tick is not None else None,
        "voices": sum(1 for e in sequence.events if e[1] != 0xFF and (e[1] & 0xF0) == 0x90),
    }
    return pcm, info


def write_wav(path: Path, pcm: np.ndarray, sample_rate: int, peak: float = 32767.0) -> None:
    scale = peak / max(1.0, float(np.abs(pcm).max()))
    data = np.clip(pcm * scale, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(data.tobytes())


def _setup(iso: ISO9660, entries: dict[str, Entry], out: Path, rate: int) -> None:
    global _ISO, _ENTRIES, _OUT, _RATE
    _ISO = iso
    _ENTRIES = entries
    _OUT = out
    _RATE = rate


def _init_worker(iso_path: str, out: str, rate: int) -> None:
    iso = ISO9660(iso_path)
    _setup(iso, {e.path.upper(): e for e in iso.list_files()}, Path(out), rate)


def _render_track(job: tuple[int, list[str]]) -> tuple[int, dict | None, float, str | None]:
    """Render one track to a temporary ``.npy``; return ``(id, info, peak, error)``.

    The PCM is kept on disk until every track has been rendered, because the
    final normalisation needs the loudest sample across the whole batch.
    """
    assert _ISO is not None and _OUT is not None
    bgm_id, names = job
    try:
        blobs = [_ISO.read_file(_ENTRIES[name.upper()]) for name in names]
        pcm, info = render_one(*blobs, sample_rate=_RATE)
    except Exception as exc:  # keep going on a malformed track
        return bgm_id, None, 0.0, f"{type(exc).__name__}: {exc}"
    np.save(_OUT / f"_render_{bgm_id:03d}.npy", pcm)
    return bgm_id, info, float(np.abs(pcm).max()), None


def to_ogg(wav: Path, ogg: Path) -> bool:
    exe = shutil.which(FFMPEG)
    if not exe:
        return False
    try:
        subprocess.run(
            [exe, "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "libvorbis", "-q:a", "4", str(ogg)],
            check=True,
        )
        return True
    except Exception:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--elf", type=Path, default=Path("work/iso/SLPS_251.92"))
    parser.add_argument("--out", type=Path, default=Path("work/converted/bgm"))
    parser.add_argument("--scenes-dir", type=Path, help="collect BGM ids referenced by scene JSONs")
    parser.add_argument("--ids", type=int, nargs="*")
    parser.add_argument("--rate", type=int, default=44100)
    parser.add_argument("--format", choices=["ogg", "wav"], default="ogg")
    parser.add_argument("--reuse", action="store_true", help="skip ids already in the manifest")
    parser.add_argument(
        "--jobs",
        type=int,
        # Each renderer holds a whole track plus its FFT buffers in memory, so
        # more than a few workers stops helping (and can exhaust RAM).
        default=max(1, min(4, os.cpu_count() or 1)),
        help="parallel workers (default: 4; 1 = sequential)",
    )
    args = parser.parse_args()

    elf = ELF32(args.elf)
    table = load_table(elf)
    args.out.mkdir(parents=True, exist_ok=True)

    ids = args.ids
    if args.scenes_dir:
        used: set[int] = set()
        for path in args.scenes_dir.glob("*.json"):
            ir = json.loads(path.read_text(encoding="utf-8"))
            for node in ir.get("nodes", []):
                if node.get("kind") == "command" and node.get("op") == 0x13:
                    used.add(node["bgm_id"])
        ids = sorted(used)
    if not ids:
        raise SystemExit("no BGM ids (use --ids or --scenes-dir)")

    manifest_path = args.out / "manifest.json"
    manifest: dict[str, dict] = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    if args.format == "ogg" and shutil.which(FFMPEG) is None:
        print("ffmpeg not found on PATH; writing WAV instead")
        args.format = "wav"

    # Drop PCM files left behind by an interrupted run.
    for stale in args.out.glob("_render_*.npy"):
        stale.unlink(missing_ok=True)

    used_ids: dict[int, list[str]] = {}
    with ISO9660(args.iso) as iso:
        entries = {e.path.upper(): e for e in iso.list_files()}
        for bgm_id in ids:
            if bgm_id >= len(table):
                print(f"bgm {bgm_id}: outside the BGM table; skipped")
                continue
            if args.reuse and str(bgm_id) in manifest:
                entry = manifest[str(bgm_id)]
                cached = (args.out / entry["file"]).exists()
                if entry.get("loop_start") is not None:
                    cached = cached and "intro" in entry and "loop" in entry
                if cached:
                    print(f"bgm {bgm_id}: cached")
                    continue
            _group, hd_no, sq_no, bd_no = table[bgm_id]
            names = [file_name(hd_no), file_name(sq_no), file_name(bd_no)]
            if any(name.upper() not in entries for name in names):
                print(f"bgm {bgm_id}: missing files {names}; skipped")
                continue
            used_ids[bgm_id] = names

        job_list = list(used_ids.items())
        rendered: list[tuple[int, dict, float]] = []
        jobs = max(1, args.jobs)
        if jobs == 1 or len(job_list) < 2:
            _setup(iso, entries, args.out, args.rate)
            for job in job_list:
                bgm_id, info, peak, error = _render_track(job)
                if error is not None:
                    print(f"bgm {bgm_id}: {error}; skipped")
                    continue
                rendered.append((bgm_id, info, peak))  # type: ignore[arg-type]
                print(f"bgm {bgm_id}: {used_ids[bgm_id][0]} -> {info['duration']:.1f}s ({info['voices']} notes)")  # type: ignore[index]
        else:
            with concurrent.futures.ProcessPoolExecutor(
                max_workers=min(jobs, len(job_list)),
                initializer=_init_worker,
                initargs=(str(args.iso), str(args.out), args.rate),
            ) as pool:
                for bgm_id, info, peak, error in pool.map(_render_track, job_list, chunksize=1):
                    if error is not None:
                        print(f"bgm {bgm_id}: {error}; skipped")
                        continue
                    rendered.append((bgm_id, info, peak))  # type: ignore[arg-type]
                    print(f"bgm {bgm_id}: {used_ids[bgm_id][0]} -> {info['duration']:.1f}s ({info['voices']} notes)")  # type: ignore[index]

    if not rendered:
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("nothing to render")
        return

    # Normalise every fresh track with one shared scale so their loudness
    # relationships survive.
    peak = max(item[2] for item in rendered)
    peak = min(peak, 32767.0) if peak > 0 else 32767.0
    for bgm_id, info, _peak in rendered:
        pcm = np.load(args.out / f"_render_{bgm_id:03d}.npy")
        stem = f"bgm_{bgm_id:03d}"
        wav = args.out / f"{stem}.wav"
        write_wav(wav, pcm, args.rate, peak=peak)
        if args.format == "ogg":
            ogg = args.out / f"{stem}.ogg"
            if to_ogg(wav, ogg):
                wav.unlink(missing_ok=True)
                outfile = ogg.name
            else:
                outfile = wav.name
        else:
            outfile = wav.name
        entry = {"file": outfile, **info}
        # Split at the CSL loop points so playback can repeat only the loop
        # body instead of the intro too.
        if info.get("loop_start") is not None and info.get("loop_end") is not None:
            start = int(info["loop_start"] * args.rate)
            end = min(len(pcm), int(info["loop_end"] * args.rate))
            if start > 0 and end > start:
                for suffix, part in (("intro", pcm[:start]), ("loop", pcm[start:end])):
                    part_stem = f"{stem}_{suffix}"
                    part_wav = args.out / f"{part_stem}.wav"
                    write_wav(part_wav, part, args.rate, peak=peak)
                    if args.format == "ogg":
                        part_ogg = args.out / f"{part_stem}.ogg"
                        if to_ogg(part_wav, part_ogg):
                            part_wav.unlink(missing_ok=True)
                            entry[suffix] = part_ogg.name
                        else:
                            entry[suffix] = part_wav.name
                    else:
                        entry[suffix] = part_wav.name
        manifest[str(bgm_id)] = entry
        (args.out / f"_render_{bgm_id:03d}.npy").unlink(missing_ok=True)

    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {len(rendered)} BGM tracks to {args.out}")


if __name__ == "__main__":
    main()
