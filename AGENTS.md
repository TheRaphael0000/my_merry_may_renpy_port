# AGENTS.md — My Merry May PC port

## Objective
Create a PC port of the PS2 visual novel **My Merry May** (KID, `SLPS-251.92`) using
existing libraries, driven by data extracted from the user's ISO. First milestone is a
vertical slice (opening + one scene); full port later.

**Important:** this ISO is a **ROM-hack / fan modification** of KID's original game
(likely an English fan translation — filename `MyMerryMay_EN.iso`, volume still
`MY_MERRY_MAY`, boot file still `SLPS_251.92`). The port should reproduce the *hacked*
build's behavior, not the Japanese retail original. Static analysis of the ELF may
reflect the hack's modifications; do not assume stock KID behavior.

## User decisions (confirmed)
- Engine: **Ren'Py** (Python).
- Scope: **vertical slice first**.
- Reference: **ISO only** (no emulator captures, transcript, or guide).
- Distribution: **public release** — ship only code/converters; users supply their own ISO.
  Never commit `.iso`, `work/`, `game/assets/`, `game/cache/`, or `game/library/`.

## Environment
- Windows, PowerShell. `&&` is invalid in this PowerShell; use `;` or separate commands.
- Python 3.13 (`python`, not `py`), Pillow installed via `python -m pip install --user Pillow`.
- `git` 2.35.1, 7-Zip at `C:\Program Files\7-Zip\7z.exe`, ffmpeg at
  `C:\Program Files\ffmpeg-7.1.1-full_build\bin\ffmpeg.exe`.
- Rust/cargo available (`C:\Users\Rapha\.cargo\bin`), MSVC `cl.exe`, dotnet.
- Working dir: `G:\emulations\games\ps2\my_merry_may_recomp`.

## ISO facts (read-only analysis)
- `MyMerryMay_EN.iso` = 1,742,536,704 bytes; volume `MY_MERRY_MAY`; boot
  `SYSTEM.CNF` → `cdrom0:\SLPS_251.92;1`, `VER=1.03`, `VMODE=NTSC`.
- 547 files / 22 folders. `SLPS_251.92` is a MIPS ELF **with debug symbols**.
- `SLPS_251.92` contains ~130 `oscr*` opcode-handler symbols
  (`oscrBgDisp`, `oscrCharDisp`, `oscrVoPly`, `oscrSoundBgmPlay`, `oscrSentakuWrite`,
  `oscrIfZero`, ...) and tens of thousands of `sc0101_xxxx` labels — key to decoding
  the script VM statically.
- Folders:
  - `A000` (642 MB): images — CPS-compressed `TIM2` and `ogdt`.
  - `A020` (24 MB): `ogdt` images.
  - `A040`–`A220`: `IECS` sequenced-music containers (SCEI chunks `sreV`, `daeH`, others).
  - `A240` (100 MB): MPEG-2 program streams (`00 00 01 BA`).
  - `A980` (938 MB): unclassified, likely voice/ADX-style audio.
  - `OLM` (3.7 MB): `MWo3` (Sony movie) containers.
  - `MODULES`: PS2 IRX modules.

## Critical format finding (2026-11-30)
KID image files are **CPS-compressed** with a 4-byte prefix:
- Bytes `0..2` (big-endian 24-bit) = decompressed size; byte 3 = flags/version.
- Decompressed payload starts at offset 3 (first byte is `0x54` etc.).
- After decompression the payload begins with `TIM2` or `ogdt` at offset 0.
- Detection: magic `"TIM2"` or `"ogdt"` at **offset 4** of the raw file.
- CPS algorithm: stream of chunks; high bit set = back-reference
  (`offset = 1 + ((b & 3) << 8 | next)`, `len = ((b & 0x7C) >> 2) + 3`),
  otherwise literal run of `b + 1` bytes. Output length = BE u32 >> 8.
- `TIM2` header after decompression: `"TIM2"`, u16 version (4), u16 picture count,
  8 reserved bytes; each picture header is 48 bytes:
  total_size, palette_size, image_size (u32 LE), header_size (u16), colors (u16),
  paletted, mipmaps, clut_type, bpp, width (u16), height (u16), GS regs.
  bpp codes: 1=RGBA5551, 2=RGB888, 3=RGBA8888, 4=indexed4, 5=indexed8.
  Palette may be swizzled (bit 0x80 of clut_type = linear); 8-bit CLUT often needs
  the 8x2 block de-linearization. GS tex0 bit 55 indicates 16x8 pixel swizzle.
  Alpha values in 0..128 must be scaled to 0..255.
- `ogdt` header: magic, u32 format (0=RGBA, 1/2=RGB5551 or RGB888 depending on
  payload size, 0x13=indexed8, 0x14=indexed4), u16 tile_w, u16 tile_h, u8 cols,
  u8 rows; pixels start at +32; CLUT starts at `48 + frames * pixels` and needs the
  8x2 de-linearization for indexed8.
- TIM2 indexed4 nibble order: **low nibble first** (even x). The local kidfile
  oracle duplicates the low nibble for both pixels (bug), so our output intentionally
  differs there; our version matches the other KID decoder (Godot tool) and produces
  cleaner glyphs. TIM2 indexed8 and `ogdt` indexed8 match the oracle exactly.

## Existing code in repo
- `tools/iso9660.py` — minimal read-only ISO9660 parser (direct extent reads, no 7-Zip).
- `tools/iso_inventory.py` — writes `docs/inventory.csv` with kind/detail/head_hex.
- `tools/iso_extract.py` — `--iso --out [--prefix ...] [--name ...] [--max-size N]`.
- `tools/cps.py` — CPS decompressor + `candidate_offsets()` scanner (done).
- `tools/tim2.py` — rewritten TIM2 decoder (done).
- `tools/ogdt.py` — new ogdt tiled-image decoder (done).
- `tools/convert_images.py` — scans files for CPS-wrapped TIM2/ogdt payloads,
  decompresses, decodes and writes PNGs (done). Verified on the extracted subset:
  **63 files scanned → 81 PNGs, 0 failures**.
- `.gitignore`, `LICENSE` (MIT for our code only), `README.md`, `AGENTS.md` scaffolded.
- `docs/inventory.csv` generated; `docs/image-formats.md` documents the codecs.
- A local, **gitignored** reference clone of `malucard/kidfile` (unlicensed — do NOT
  vendor or ship) lives at `work/vendor/kidfile`, used only as a format oracle.
  `kidfile/examples/dump.rs` was added locally; its Cargo.toml was patched locally
  with `bytemuck = { version = "1.22.0", features = ["derive"] }` so it builds.

## Next steps (in order)
1. ~~Implement image pipeline~~ **DONE** (CPS, TIM2, ogdt, convert_images).
2. Analyze `SLPS_251.92` with REA / Python to map `oscr*` dispatch table, label table
   (`sc0101_*`), script blob locations, and text encoding (likely Shift-JIS).
3. Define JSON IR (`{scene, commands:[{op,args}], text:[...]}`) and a Ren'Py mapper;
   scaffold `game/` with `options.rpy`, `script/*.rpy`, external asset path config.
4. Vertical slice: opening + first scene; verify text, images, voice sync, menus,
   save/load. Document approximations in `docs/opcode-map.md`.
5. Scale to full game with a coverage checker (every referenced asset exists).

## Legal boundary
- The ISO is a **ROM-hack of KID's copyrighted game**: KID/rightsholders own the
  original art, audio, video and engine code; the fan-hack's translation/patches may
  carry separate rights. Public release must account for both.
- Copyrighted assets (art, audio, video, script text) stay in `work/` and are gitignored.
- Public build is a converter/loader requiring the user's own legally obtained ISO.
  Do not ship the ROM-hack patch itself, extracted assets, or translated script text.
- `malucard/kidfile` has no license: use only as a local dev oracle, never distribute.
