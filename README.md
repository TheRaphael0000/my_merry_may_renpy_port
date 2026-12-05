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
- Python packages: `python -m pip install -r requirements.txt` (Pillow, numpy,
  capstone)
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
python build.py --iso path\to\MyMerryMay_EN.iso --build --renpy path\to\renpy
```

This extracts and converts everything from your ISO and packages a playable
copy into `dist/`. `--renpy` points at the Ren'Py executable (the SDK's
`renpy.exe`); `build.py` uses it for `--lint`/`--run` and, with `--build`, the
SDK launcher that packages the game.

To package a single platform instead of every package, select it with
`--build-package` (`pc`, `win`, `linux`, `mac`, `market`, `web` or `android`).
Android is built with Ren'Py's RAPT/gradle toolchain, so it needs RAPT and the
Android SDK installed in the Ren'Py launcher; its APK is written to `dist/`.

```powershell
python build.py --iso path\to\MyMerryMay_EN.iso --build-package linux
python build.py --iso path\to\MyMerryMay_EN.iso --build-package mac
python build.py --iso path\to\MyMerryMay_EN.iso --build-package android
```

To package the project that is already built without extracting anything from
the ISO again, use `--package-only` (no `--iso` needed):

```powershell
python build.py --package-only --renpy path\to\renpy
python build.py --package-only --build-package linux --renpy path\to\renpy
```

## Using the official soundtrack CD

The game's music is sequenced data (Sony CSL/IECS), and the build renders it to
OGG with a software synthesiser. If you own the official **My Merry May Sound
Collection** CD, you can use its tracks instead of the rendered versions:

1. Settings → **Music source** → **Choose folder**, pick the folder that holds
   the CD rip (FLAC, OGG/OPUS, MP3 or WAV).
2. Toggle **CD soundtrack** on. The change applies immediately — the track that
   is playing restarts from the CD version.
3. Toggle it off (or press **Clear**) to return to the rendered music at any
   time.

Both CD editions are recognised automatically:

| Edition | Track layout |
| --- | --- |
| 32-track (with the songs) | `01` = opening (BUG?), `02`–`31` = BGM 1–30, `32` = ending |
| 30-track (BGM only) | `01`–`30` = BGM 1–30 |

In the Music gallery each row gets **MIDI** and **CD** buttons so both versions
can be auditioned; the CD button is disabled for tracks the chosen release does
not contain, and missing files fall back to the rendered music. The CD itself is
not shipped or required — without it, everything still plays from the disc data.
