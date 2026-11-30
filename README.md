# My Merry May — PC port (work in progress)

A PC port of the PS2 visual novel **My Merry May** (KID, SLPS-251.92), built on
[Ren'Py](https://www.renpy.org/). The source ISO is a **ROM-hack / fan modification**
of KID's original game (likely an English fan translation), so the goal is a faithful
port of *that hacked build*, driven by data extracted from the user's disc.

## Legal / distribution model

This repository contains **only code and documentation**. Copyrighted game
assets (images, music, voice, video and script text) are not committed. To
build a playable copy, you must supply your own legally obtained copy of the
game; the tools extract and convert assets locally.

## Current status

- [x] ISO inventory and format identification
- [x] Image decoders (CPS + TIM2 / ogdt) and PNG converter
- [ ] Audio decoders (IECS / voice) and video conversion
- [~] Script bytecode decoder and JSON IR (first-pass `tools/decode_scripts.py`; operand map still in progress)
- [~] Ren'Py project generator (`tools/render_renpy.py`; minimal generated scene)
- [ ] Vertical slice (opening + first scene; not yet fully assembled/playable)

## Layout

```
tools/    Extraction, decoding and build utilities (Python 3.13+)
docs/     Format notes, inventory, opcode map
game/     Ren'Py project; game/assets/ is generated and gitignored
work/     Extracted disc contents (gitignored)
```

## Quick start (once the pipeline is complete)

```powershell
py -3 tools/iso_inventory.py --iso MyMerryMay_EN.iso --out docs/inventory.csv
py -3 tools/iso_extract.py --iso MyMerryMay_EN.iso --out work/iso
py -3 tools/build_renpy.py --work work --out game
```

See `docs/` for the reverse-engineering notes that justify each conversion.
