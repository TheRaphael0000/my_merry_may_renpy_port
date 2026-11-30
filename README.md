# My Merry May - PC port (work in progress)

A PC port of the PS2 visual novel **My Merry May** (KID, SLPS-251.92), built on
[Ren'Py](https://www.renpy.org/). The source ISO is a **ROM-hack / fan modification**
of KID's original game (likely an English fan translation), so the goal is a faithful
port of *that hacked build*, driven by data extracted from the user's disc.

## Scope

Core gameplay only: backgrounds, script, choices/branching and scene flow.
The original title/save/config/gallery menus are **out of scope**; Ren'Py's
built-in equivalents are used instead.

## Legal / distribution model

This repository contains **only code and documentation**. Copyrighted game
assets (images, music, voice, video and script text) are not committed. To
build a playable copy, you must supply your own legally obtained copy of the
game; the tools extract and convert assets locally.

## Current status

- [x] ISO inventory and format identification
- [x] Image decoders (CPS + TIM2 / ogdt) and PNG converter
- [x] Background CG extraction (`LOC_MMM_BG_R00` -> packed `A000\A014.` -> PNG)
- [x] Script VM decoding: operand lengths, text records, labels, gotos and choices
- [x] Full story script: all 18 blocks of program 1 (5,112 dialogue lines,
      36,616 words, 14 menus)
- [x] Ren'Py scene generator (backgrounds, menus, labels/jumps, waits, fades)
- [ ] Audio: sequenced IECS BGM needs a synthesiser; voice/CDXA not yet converted
- [ ] Character sprite rendering and voice sync

## Layout

```
tools/    Extraction, decoding and build utilities (Python 3.13+)
docs/     Format notes, inventory, opcode map
game/     Ren'Py project; game/assets/ is generated and gitignored
work/     Extracted disc contents (gitignored)
```

## Quick start

Python 3.13 (`python`, not `py`; `&&` is invalid on this PowerShell). Use the
Ren'Py **8.6.2** SDK; do not use the bundled `work/renpy-sdk` (it is Ren'Py
7.4.11 and cannot analyze this project).

```powershell
# 1. extract disc contents (read-only ISO9660)
python tools\iso_extract.py --iso MyMerryMay_EN.iso --out work\iso

# 2. slice + decode the packed background archive (uses the CG table in the ELF)
python tools\cg_extract.py --iso MyMerryMay_EN.iso --elf work\iso\SLPS_251.92 --out work\converted\cg

# 3. build the story scenes (program 1 = story; blocks 0-17 = scene entry points)
python tools\build_game.py --overlay work\iso\OLM\O1 --elf work\iso\SLPS_251.92 --cg-manifest work\converted\cg\manifest.json --program 1 --blocks 0-17 --game game

# 4. copy generated images into the (gitignored) game assets
New-Item -ItemType Directory -Force game\assets\images\cg | Out-Null
Copy-Item work\converted\cg\*.png game\assets\images\cg\

# 5. check + run with the Ren'Py 8.6.2 SDK
<renpy-8.6.2-sdk>\renpy.exe game lint
<renpy-8.6.2-sdk>\renpy.exe game
```

`game/script.rpy` jumps to `p1b00` (block 0 of program 1). Every other block is
generated as its own label and is reachable through the script's own menus and
gotos.

See `docs/` for the reverse-engineering notes that justify each conversion.
