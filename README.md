# My Merry May - PC port

A PC port of the PS2 visual novel **My Merry May** (KID), built on
[Ren'Py](https://www.renpy.org/) and driven by data extracted from your own disc.
This repository contains only code and documentation — no game assets.

## What this is (and is not)

This is a **port, not a 1:1 recompilation**. The original PS2 engine is not
emulated: there is no MIPS interpreter, no GS rasteriser and no SPU2. Instead the
build reads the data out of your disc — script text and opcodes, backgrounds,
sprites, voices, sequenced BGM, sound effects, movies — and rebuilds the game on
Ren'Py's engine, interpreting the script VM's commands in Python and Ren'Py
statements.

The story, branches, choices and asset data come from the disc, but the
presentation is a faithful *approximation*, not a cycle-accurate copy. Expect
differences from the console in fonts, text metrics, transitions, motion timing,
audio mix (the CSL BGM is re-synthesised, not emulated), menu behaviour, and
details the port has not reconstructed yet (e.g. the ending staff roll). The goal
is to make the game playable and recognisably the same, not to reproduce the PS2
binary one-to-one.

## Screenshots

### Main menu

![Main menu](docs/screenshots/main_menu.png)

### ADV dialogue

![ADV dialogue](docs/screenshots/ADV.png)

### NVL narration

![NVL narration](docs/screenshots/NVL.png)

### Choice selection

![Choice selection](docs/screenshots/choice.png)

Captured from a build using the author's own disc. All game art, audio and text
remain © KID and the respective rightsholders.

## Requirements

- Python 3.13 (`python`) and `ffmpeg` on `PATH`
- The Ren'Py **8.6.2** SDK
- The **English-patched ISO** from
  [pwnkyderedere/mmm-english-patch](https://github.com/pwnkyderedere/mmm-english-patch)
  (patch `MyMerryMay_EN.bps` onto your own dump of the Japanese disc)

The patched ISO is 1,742,536,704 bytes. Verify it before building:

| Hash | Value |
| --- | --- |
| MD5 | `99e7fe8de60b20758178f45a06a957ee` |
| SHA-1 | `6d697508ce87240dc8ab6cb2bcc71944beeadc00` |
| SHA-256 | `a4b0cbeb41c58bf83e6be9f73b1e7c54286441f3c4da89c0f4804d7c7c0952c3` |

```powershell
Get-FileHash -Algorithm SHA1 path\to\MyMerryMay_EN.iso
```

## Build

```powershell
python build.py --iso path\to\MyMerryMay_EN.iso --build
```

This extracts and converts everything from your ISO and packages a playable
copy into `dist/`.
