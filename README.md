# My Merry May - PC port (work in progress)

A PC port of the PS2 visual novel **My Merry May** (KID, SLPS-251.92), built on
[Ren'Py](https://www.renpy.org/). The source ISO is a **ROM-hack / fan modification**
of KID's original game (likely an English fan translation), so the goal is a faithful
port of *that hacked build*, driven by data extracted from the user's disc.

## Scope

Core gameplay plus simple menus: backgrounds, script, choices/branching, scene
flow, character sprites, voicelines, and a **simple custom load/save menu** using
ISO assets. The original game's complex menus are not recreated.

See [`ROADMAP.md`](ROADMAP.md) for current status and remaining work.

## Legal / distribution model

This repository contains **only code and documentation**. Copyrighted game
assets (images, music, voice, video and script text) are not committed. To
build a playable copy, you must supply your own legally obtained copy of the
game; the tools extract and convert assets locally.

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
python build.py --iso MyMerryMay_EN.iso --reuse-assets --lint
python build.py --iso MyMerryMay_EN.iso --reuse-assets --run

# package a distributable copy (Ren'Py SDK launcher required; writes dist/)
python build.py --iso MyMerryMay_EN.iso --reuse-assets --build
python build.py --iso MyMerryMay_EN.iso --reuse-assets --build --build-package pc

# or launch/lint directly (finds the SDK via --renpy, RENPY_SDK, PATH,
# or a sibling ../renpy-8.6.2-sdk)
python start.py
python start.py --lint
```

On Windows, `start.py --screen N` centres the game window on monitor `N`
(`0` = primary, `1` = second, ...; default `1`) and ignores Ren'Py's saved
window position, so it opens there every time. `build.py --run --screen N`
uses the same launcher.

`build.py` defaults to programmes `0,1` (`O0` opening + `O1` story); use
`--programs 0,1,2` to build more, `--skip-voices` to omit voices, and
`--reuse-assets` to skip re-extraction on iterative builds. The individual
converters under `tools/` remain available for debugging.

`--build` packages the finished project with Ren'Py's `distribute` command,
using the launcher that ships with the SDK. It writes to `dist/` by default
(`--build-dest DIR` to change it) and builds every platform package unless
`--build-package` names one or more of `pc`, `win`, `linux`, `mac` or `market`.
The packaged build contains the extracted assets, so keep it local unless you
have the rights to distribute them.

`game/script.rpy` jumps to `o0p0b00` (the real opening in `OLM\O0`). See `docs/`
for the reverse-engineering notes behind each conversion.
