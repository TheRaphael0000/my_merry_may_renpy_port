# My Merry May - PC port (work in progress)

A PC port of the PS2 visual novel **My Merry May** (KID, SLPS-251.92), built on
[Ren'Py](https://www.renpy.org/). The source ISO is a **ROM-hack / fan modification**
of KID's original game (likely an English fan translation), so the goal is a faithful
port of *that hacked build*, driven by data extracted from the user's disc.

## Scope

Core gameplay plus simple menus: backgrounds, script, choices/branching, scene
flow, character sprites, voicelines, and a **simple custom load/save menu** using
ISO assets. The original game's complex menus are not recreated.

## Legal / distribution model

This repository contains **only code and documentation**. Copyrighted game
assets (images, music, voice, video and script text) are not committed. To
build a playable copy, you must supply your own legally obtained copy of the
game; the tools extract and convert assets locally.

## Current status

- [x] ISO inventory and format identification
- [x] Image decoders (CPS + TIM2 / ogdt) and PNG converter
- [x] Background CG extraction (`LOC_MMM_BG_R00` -> `A000\A014.` -> PNG)
- [x] Script VM decoding: operands, text records, labels, gotos, choices
- [x] Opening (`O0`) + main story (`O1`): 36 blocks, 9,539 dialogue lines,
      73,294 words, 25 menus
- [x] Character sprites (`stand_brc` -> `A018`, `LOC_KUTI_R00` -> `A01A`) with
      per-sprite mouth alignment
- [x] Voice lines (CD-XA ADPCM in `A980` -> OGG, 44.1 kHz) with mouth flap
- [x] Simple custom load/save menu using ISO assets
- [ ] IECS BGM synthesis (sequenced audio)
- [ ] Lip-sync from `LOC_RSYNC_R00` (currently a fixed flap)
- [ ] Story flow between overlays / remaining `O2`-`O7` scenes

## Layout

```
tools/    Extraction, decoding and build utilities (Python 3.13+)
docs/     Format notes, inventory, opcode map
game/     Ren'Py project; game/assets/ is generated and gitignored
work/     Extracted disc contents (gitignored)
```

## Quick start

Python 3.13 (`python`, not `py`; `&&` is invalid on this PowerShell). Use the
Ren'Py **8.6.2** SDK; do not use the bundled `work/renpy-sdk` (Ren'Py 7.4.11).
External tools: `ffmpeg` must be on `PATH` (voice OGG encoding).

```powershell
# build everything (minimum extraction, asset decode, scene generation, copy)
python build.py --iso MyMerryMay_EN.iso

# optional: run Ren'Py lint or launch, reusing the built assets
python build.py --iso MyMerryMay_EN.iso --reuse-assets --lint --renpy <path-to-renpy.exe>
python build.py --iso MyMerryMay_EN.iso --reuse-assets --run  --renpy <path-to-renpy.exe>
```

`build.py` defaults to programmes `0,1` (`O0` opening + `O1` story); use
`--programs 0,1,2` to build more, `--skip-voices` to omit voices, and
`--reuse-assets` to skip re-extraction on iterative builds. The individual
converters under `tools/` remain available for debugging.

`game/script.rpy` jumps to `o0p0b00` (the real opening in `OLM\O0`). See `docs/`
for the reverse-engineering notes behind each conversion.
