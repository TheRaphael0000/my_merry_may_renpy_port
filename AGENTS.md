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
- **Scope: core gameplay + simple menus** (2026-11-30, revised). Port
  backgrounds, music/SE/voice, script text, choices/branching, scene flow,
  character sprites and voicelines. Also provide a **simple custom Ren'Py
  load/save menu** using assets from the ISO — not a recreation of the original
  game's complex menus (title/config/gallery/extras stay on Ren'Py defaults).
- **Do not launch the game ourselves** to test visual changes (2026-12-01).
  Rebuild, run `--lint`, and ask the user to try the scene instead.
- **Sprite tuning belongs in `tools/render_renpy.py`**, not in extraction, so
  the generated Ren'Py script stays the single source of layout truth.
- Sprite rendering follows the ISO (2026-12-02): each 512x512 frame is drawn at
  1:1 with its **bottom-centre at the scripted x and y=480** (the engine's
  `setObjXY(object, x, 480)`), applying only the scripted `ChrSclAuto` scale.
  There is no content-bbox scaling, no side-by-side spreading and no automatic
  shrinking; characters may overlap/crop exactly as the script places them.
  The **speaking character is still drawn in front** of the others.

## Environment
- Windows, PowerShell. `&&` is invalid in this PowerShell; use `;` or separate commands.
- Python 3.13 (`python`, not `py`), Pillow installed via `python -m pip install --user Pillow`.
- `git`, `7z`, `ffmpeg` and `ffprobe` on `PATH`.
- Rust/cargo, MSVC `cl.exe`, and `dotnet` on `PATH`.
- Working dir: this repository (the session's current directory).
- Rebuild + verify loop (no ISO re-extraction needed):
  `python build.py --iso MyMerryMay_EN.iso --reuse-assets --programs 0-7`, then
  `python start.py --lint` (expect `58 menus, 1,999 images, 20 screens`).
- Asset extraction is parallel by default (`--jobs` on `voice_extract.py`,
  `cg_extract.py`, `sprite_extract.py`, `sprite_compose.py` and `render_bgm.py`;
  BGM defaults to 4 workers for memory). `build.py` passes `--merge`/`--reuse`
  so a repeated or interrupted build only converts missing voices and BGM
  tracks; delete `work/converted/voice` or `work/converted/bgm` to force those
  to be regenerated after changing the decoders/encoders.
- `python start.py --screen N` launches the game on Windows and centres its
  window on monitor N (`0` = primary, `1` = second, ...; default `1`). Ren'Py's
  saved window position is ignored so it lands there every run. `build.py
  --run --screen N` uses the same launcher.
- Distribution build (needs the full SDK with its `launcher` project):
  `python build.py --iso MyMerryMay_EN.iso --reuse-assets --build` writes
  platform packages to `dist/`; `--build-package pc|linux|mac` selects a single
  package (Android uses the launcher's RAPT/gradle `android_build` command and
  needs RAPT installed), and `--build-dest DIR` changes the output directory.
  `--package-only` (alias `--no-extract`) repackages the existing `game/`
  folder without an ISO.

## ISO facts (read-only analysis)
- `MyMerryMay_EN.iso` = 1,742,536,704 bytes; volume `MY_MERRY_MAY`; boot
  `SYSTEM.CNF` → `cdrom0:\SLPS_251.92;1`, `VER=1.03`, `VMODE=NTSC`.
- 547 files / 22 folders. `SLPS_251.92` is a MIPS ELF **with debug symbols**.
- **The game opens in `OLM\O0`, not `O1`.** `prog_read(n)` loads
  `cdrom0:\OLM\O%x.;1`; programme 0 = `O0` (dorm prologue, first line
  "This student dorm, carved out of part of the hill behind the school, ...",
  block 0 at `0x4d9300` / file `0x5d00`). Programme 1 = `O1` is the later main
  story (`sc0101`, `0x4d7c80` / file `0x4680`).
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
- `build.py` — one-shot build: extracts the minimum from the user's ISO, runs
  every converter, generates the scenes and copies assets into `game/`.
  (`--reuse-assets`, `--skip-voices`, `--programs`, `--lint`, `--run`.)
- `tools/iso9660.py` — minimal read-only ISO9660 parser (direct extent reads, no 7-Zip).
- `tools/iso_inventory.py` — writes `docs/inventory.csv` with kind/detail/head_hex.
- `tools/iso_extract.py` — `--iso --out [--prefix ...] [--name ...] [--max-size N]`.
- `tools/cps.py` — CPS decompressor + `candidate_offsets()` scanner (done).
- `tools/tim2.py` — rewritten TIM2 decoder (done).
- `tools/ogdt.py` — new ogdt tiled-image decoder (done).
- `tools/convert_images.py` — scans files for CPS-wrapped TIM2/ogdt payloads,
  decompresses, decodes and writes PNGs (done). Verified on the extracted subset:
  **63 files scanned → 81 PNGs, 0 failures**.
- `tools/cg_extract.py` — reads `LOC_MMM_BG_R00` from the ELF, slices the packed
  archive `A000\A014.` from the ISO, and decodes every background CG (done).
  **342 images, 0 failures**; writes `manifest.json` (CG id → PNG + size).
- `tools/decode_scripts.py` — verified script-VM decoder (opcodes, operands,
  4-word text records, block boundaries); emits the JSON IR.
- `tools/render_renpy.py` — walks IR `nodes` and emits Ren'Py scenes with
  backgrounds, fades, dialogue, menus and waits.  Owns character layout
  (`layout_characters`, `ensure_bboxes`, `scene_widths`), speaker attribution
  (`speaker_maps`, `slot_votes`/`note_sprite`/`slot_identity`) and the
  foreground/z-order logic (`set_front`, `emit_chars`).
- `tools/sprite_extract.py` — slices body (`stand_brc` -> `A018`) and mouth
  (`LOC_KUTI_R00` -> `A01A`) frames for the sprite ids the story uses.
- `tools/sprite_compose.py` — overlays each sprite's mouth frames at that
  sprite's own computed offset (it varies by character/pose) and writes
  `char_NNNN_0/1.png` plus a manifest with the frame `bbox`.
- `tools/voice_extract.py` — decodes CD-XA ADPCM voices from `A980`..`A983`
  (22050 Hz) to OGG/WAV.
- `tools/iecs.py` — Sony CSL HD/SQ/BD parser and software synthesiser
  (programs/keymaps/samples/VAG + Sony-MIDI sequence -> 44.1 kHz stereo).
- `tools/render_bgm.py` — renders the used BGM triplets to OGG via the BGM id
  table at `0x2d0c60`.
- `tools/build_game.py` — decodes/renders all story blocks, merges characters,
  generates images, and writes the mouth-flap helper.
- `.gitignore`, `LICENSE` (MIT for our code only), `README.md`, `AGENTS.md` scaffolded.
- `docs/inventory.csv` generated; `docs/image-formats.md` documents the codecs.
- `docs/ignored-commands.md` is the **living checklist** of script opcodes the
  renderer still ignores, ordered by importance. Keep it current (see step 12).
- A local, **gitignored** reference clone of `malucard/kidfile` (unlicensed — do NOT
  vendor or ship) lives at `work/vendor/kidfile`, used only as a format oracle.
  `kidfile/examples/dump.rs` was added locally; its Cargo.toml was patched locally
  with `bytemuck = { version = "1.22.0", features = ["derive"] }` so it builds.

## Project status (2026-12-02)
All eight programmes (O0..O7) decode and render end to end.
- **Coverage:** 8 programmes × 18 blocks → **114 scenes**, **31,641 dialogue
  blocks**, **58 menus**. Lint clean (18 screens) at `game/script` ≈ 3.4 MB.
- **Sprites:** **827** sprite indices / **1,654** frames (`char_NNNN_0/1.png`,
  512×512) resolved via `stand_brc` → `A018` (body) and `LOC_KUTI_R00` → `A01A`
  (mouth), composited per sprite with a computed mouth offset. The set now also
  includes the sprites referenced by `ChrDspw` (0x40) and `ViewBgChar` (0x3C).
- **Audio:** **3,179** voices at 44.1 kHz (`assets/voice/vNNNNN.ogg`) and **30**
  BGM tracks rendered from the IECS/CSL data. Backgrounds: **342** CGs.
- **Layout verification:** 15,884 single-sprite frames and 3,794 two-sprite
  frames have no overlap; 827 three-sprite frames keep full size and overlap.
- **Character draw order and sprite commands (2026-12-05):** `op 0x3E ChrPri`
  is decoded and applied per slot (high byte = slot 0; lower rank is nearer the
  viewer). It is authoritative for the shot, so the speaker-front heuristic now
  runs only in scenes that never issue `ChrPri`; `op 0x0d` still retargets the
  mouth flap at the speaker. `op 0x46 ChrErsW` and `op 0x57 ObjErs0` erase their
  slot sets (and clear stale layout/alpha state), `op 0x4A ChrCol` applies the
  scripted alpha presets (`2` = 0.75, `4`/`5` = 0.5) as a `Transform`,
  `op 0x4E ChrDspEx` shows its close-up in the addressed slot, and `op 0x5C
  ChrScln` sets an instant scale. `op 0x59 ChrAnm0` is a no-op because the port
  already drives the mouth from the voice envelope.
- **Effect commands (2026-12-05):** `op 0x34`/`0x35` fade a semi-transparent
  `filter_overlay` over the live scene (NVL flashbacks), `op 0x45 ViewTR`
  animates the camera viewport and character zoom to its packed `(x,y,w,h)`
  target, `op 0x4D Qua`/`0x4C EffQuaSta` shake the screen or one character,
  `op 0x15`/`0x16`/`0x70` start/continue/stop the ambient sunlight/rain/reflection
  overlays, and `op 0x5A EffectMMM0` drives the same rain particles (types
  2/4/5). `op 0x54 Rrnd` renders the random/division card-game variables.
  Effects are held in `mmm_effect_active` and are not cleared at scene-label
  boundaries, so weather/light persists across pages and blocks until the script
  stops it. The overlays use `SnowBlossom` particles for rain and sunlight
  motes; the `0x5A`/`0x34` operand-specific colour/geometry details are still
  approximate.
- **Variable-length script commands:** `0x45 ViewTR` is 5 words (4 operands),
  `0x4D Qua` is 3 words for modes 2..4, and `0x5A EffectMMM0` is 8/14/12 words
  for types 2/4/5. The decoder now resolves these through `command_length()`
  instead of the static `OPCODE_LENGTHS` table.
- **Speaker attribution:** `op 0x0d` operand 0 is the speaker id
  (3=Reu, 4=Lease, 5=Hitoe, 6=Motomi, 7=Tae, 8=Misao, 9=Ryo, 10=Kyohei,
  2=Kyosuke). `render_renpy.speaker_maps` votes over every decoded scene
  (single-character shots weight 2) and keeps sprites with ≥0.55 purity and
  names with ≥0.6 consistency; `render` then raises the speaker to `zorder 1`
  (others 0) only while `ChrPri` has not authored the shot, and falls back to
  the slot's last 8 sprites (≥60% majority) when the current sprite has no
  confident owner.
- **ADV window colours (2026-12-01):** the original's four window colors
  (OptWinColMsg: Green/Blue/Red/Black) are selected by
  `game_system[0] & 0xf` in `objSerihuWindow` (0x15c730) and drawn at 2x. Ported
  as `persistent.textbox_color` in the settings screen (**Blue** is the
  original/default choice; a one-time migration resets the old Black default);
  `build.py`'s `write_textbox_frames` generates 9-slice `textbox_<color>.png`
  frames (dark body = half the palette value, bright accent border = doubled
  value), and the existing opacity slider still applies via a `Transform`.
- **Dialogue position (2026-12-01):** the say window is raised off the bottom
  edge to match the original (`xsize 600`, bottom at y=389), so a strip of the
  scene shows below it.
- **ADV click-to-continue cursor (2026-12-02):** every ADV `Character` is
  defined with `ctc=adv_cursor_ctc, ctc_position="nestled-close"`
  (`tools/render_renpy.CHARACTER_CTC`), which draws the cursor immediately after
  the final character of a finished line. The cursor is the A000\A001 diamond
  animated through its three rotation frames (0.15 s each) inside a fixed cell
  (34x24 for the text and the NVL corner, 22x16 for the choice list) while
  bobbing 2x3 px; `build.py` writes
  `assets/images/menu/adv_cursor_<color>_<frame>.png` and
  `choice_cursor_<color>_<frame>.png`, tinted per textbox colour. The same
  displayable is the NVL bottom-right marker and sits on both sides of the
  focused choice answer. NVL narration itself (`nvl_narrator`, kind `nvl`) has
  no inline ctc.
- **Pause menu (2026-12-01):** shown over the live scene (no backdrop), centred,
  in the same generated message-window frame as the dialogue box, sized like the
  original (220 px wide, bottom y=290) with a tight 16 px button list. Buttons:
  Save, Load, Quick Save, Quick Load, Options, Controls, Quit Game, Back;
  `controls` is a basic Ren'Py bindings screen. Quit Game opens a small
  original-style confirmation (glow bar on the focused answer) and returns to
  the main menu on Yes.
- **Lip-sync (2026-12-01):** `LOC_RSYNC_R00` -> `A000\A01B` holds a 60 Hz u16
  amplitude envelope per voice; `tools/rsync_extract.py` writes
  `assets/voice/voice_sync.json` and `mouth_flap(sprite, voice_id)` opens the
  mouth while the envelope is above 12% of its peak (falls back to the old
  12 Hz flap when a voice has no sync data).
- **NVL timing (2026-12-01):** the whole page is a single `nvl_narrator` with
  `slow_cps 1000` (fast, near-instant) and `{w=0.8}` between paragraphs, which
  keeps the NVL screen visible and avoids the whole-screen blink. The last
  paragraph waits for a click. A per-paragraph fade without the blink is still
  a polish item.
- **Motion fidelity (2026-12-02):** `op 0x31 BgUvAuto` animates the background
  source rectangle (x, y, w, h) with ATL moves, `op 0x6D BgUvSet` jumps it and
  `op 0x37 BgUvSave` records it; `op 0x2E` sets the initial camera crop.
  `op 0x38 ChrPos0Auto` slides characters and `op 0x3D ChrSclAuto` animates
  their scale (512 = 1.0) using the scripted frame counts. The per-frame
  `label ... Wait 1 ... Jnequ/IfMmm` loops are collapsed into one animation so
  the ATL is not restarted every frame. `op 0x43/0x44` fade through a black
  overlay (`fade_overlay` on the overlay layer) with the scripted frame
  counts, `op 0x02` chooses a type-specific crossfade (0/9 ≈ 0.45 s) and
  `op 0x2E`/`0x4F` crossfade over 0.5 s (including same-scene CG expression
  variants) rather than cutting to black, `op 0x50` shakes with
  `hpunch`/`vpunch`, and the type-1 `op 0x15` plays `flash`. `op 0x3C`
  ViewBgChar moves the camera and shows its sprite; `op 0x40` ChrDspw shows
  its cut-in sprite in the matching character slot (mode-specific motion is
  still approximate).
- **Screen coordinates (2026-12-02):** Ren'Py treats a float `xpos`/`ypos` as a
  *fraction* of the screen (`0.5` = centre), so every generated position must be
  an integer pixel value. The animator previously wrote `xpos 64.0`, which sent
  sprites/CGs 64 screen-widths off-screen and exposed the developer checker.
  Keep all `xpos`/`ypos` emissions integer.
- **Playtest fixes (2026-12-01):** ADV text uses a fixed 584x139 box at (28,308)
  with the speaker inline and quoted (`Hitoe: "..."`), and pages at 200 chars on
  word boundaries. Sprites are drawn 1:1 with their bottom-centre at the
  scripted x/y (ISO `setObjXY`), and crossfade over 0.5 s on expression changes.
  CG id 0 fades to
  black instead of showing `cg_000`, and `op 0x2E` UV rectangles are
  cropped/scaled to the screen for the scripted CG zooms. Choices use a 360 px
  minimum width and the top `A001` diamond.
- **Title screen (2026-12-01, first pass):** `label splashscreen` fades in the
  KID publisher logo (`A000\A005` -> `assets/images/title/kid_logo.png`) for up
  to 3 s (click/Enter skips). Ren'Py runs it before `config.main_menu_music`, so
  the splash is silent. `main_menu` then opens on the Press Start
  stage: `cg_339_00` (or `cg_340_00` when `persistent.game_cleared`), the large
  My Merry May logo cropped from `A000\A007` at top right, a ©KID line at the
  bottom centre, and a blinking PRESS START BUTTON. Clicking/Enter plays
  `title_start.ogg` and reveals the menu. The title alternates every 1021
  frames (~17.02 s) with the original video-only A240 movie (A241 when
  cleared): title view -> movie -> title view, with the menu BGM playing
  throughout; click/Enter skips the movie. The completion-flag setter is still
  pending.
- **Menu sound effects (2026-12-01):** the common SE bank is `vab_data[0]` =
  A040 (HD) + A041 (SQ) + A042 (VAG); `tools/se_extract.py` decodes all 15 VAG
  one-shots to `assets/se/se_00..14.ogg`. Confirmed assignments: title Start
  `se_00`, cursor move `se_04`, button press `se_05`, pause open `se_06`, menu
  close `se_08`; the runtime uses stable aliases `title_start`, `menu_move`,
  `menu_press`, `pause_open`, `menu_close`. The VAG end-marker frame is trimmed
  and short edge fades are applied, because decoding that frame left a constant
  28672 DC block that popped when the game stopped the sound. `style button`
  plays move/press; pause and Back/Return/No buttons play open/close. The
  title-start sound is reserved for the new title screen.
- **BGM loops (2026-12-01):** `render_bgm.py` now writes `bgm_XXX_intro.ogg`
  and `bgm_XXX_loop.ogg` from the CSL loop markers, and scene playback does
  `play music intro` + `queue music loop`, so the intro is no longer repeated.
- **OP/ED audio (2026-12-03):** the opening song ("31. BUG? (Vocal: Aji*Coro)")
  is a standalone CD-XA stream, not an IECS track: `A980\A982.` (1286 sectors,
  104.5 s at 44.1 kHz). `build.py` decodes it to `assets/bgm/op_bug.ogg` and the
  renderer plays it under the chapter-1 opening cutscene
  (`movie_cutscene(..., stop_music=False)`, then stops it). The same song is
  gallery entry 31; `A980\A983.` is the 230 s ending song, gallery entry 32 and
  used by `label mmm_ending`.
- **CD soundtrack option (2026-12-03):** Settings -> "Music source" lets the
  user point at a folder of the official CD tracks and toggle it on/off. Two
  releases are supported: the 32-track one (01 = OP, 02..31 = BGM 1..30,
  32 = ED) and the BGM-only one (01..30 = BGM 1..30); `mmm_cd_layout` picks the
  mapping from the highest track number. `mmm_play_bgm` / `mmm_play_song`
  resolve the file at play time (falling back to the rendered/extracted OGGs),
  so the setting applies immediately: `mmm_reload_music` maps whatever is on the
  music channel back to its id and restarts it from the new source (toggling,
  changing the folder or clearing it). The music room shows a MIDI and a CD
  button per track whenever a folder is configured (`mmm_play_bgm_source`), and
  the CD button is disabled for tracks the release does not contain (OP/ED in
  the 30-track edition). "Choose folder" opens the modern Windows
  "Select Folder" dialog (IFileOpenDialog with FOS_PICKFOLDERS through ctypes),
  falling back to the classic SHBrowseForFolder dialog and then to the built-in
  `cd_folder_browser` list; `bgm_display_name` also understands the CD filenames.
- **CD reference mastering (2026-12-03):** the official *Sound Collection* is in
  `work/` (not shipped). Comparing band energies against "Spring colors", the
  synth output was ~2.5 dB shy in the sub-bass and ~3 dB shy above 2 kHz, so
  `render_bgm.master_eq` applies gentle low/high shelves before peak
  normalisation.
- **Script sound effects (2026-12-03):** `op 0x41`/`0x49` (`oscrSeSta`) pass
  their first operand to `vab_set2`, which indexes `vab_data`; entries 31..160
  are one-shot SE banks (one VAG tone each). `tools/se_script_extract.py`
  renders the ids the scenes use to `se_<id>.ogg`, and the renderer emits
  `play sound` / `stop sound` (`op 0x42`).
- **Music-room SE (2026-12-03):** the gallery is silent (no move/press/close
  sounds) so it doesn't fight the track being auditioned; every other menu keeps
  the normal SEs.
- **Arrow-key wrap (2026-12-03):** `screens.rpy` wraps `renpy.display.focus.key_handler`
  so Up on the first focusable row jumps to the bottom-most row and Down on the
  last jumps to the top (same column where possible). This applies to every
  menu: title, submenus, pause, confirmations, settings, load/save, gallery and
  the music room. Menu screens also clear the keyboard focus on `show`, so the
  first arrow press always starts from the newly opened screen rather than the
  parent button that was clicked; the title/submenu/choice highlight variables
  start at -1 so that first press is visible.
- **Main menu (2026-12-01):** after Press Start the menu is drawn directly over
  the title art: New Game, Continue (Load / Quick Load / Short Cut), Extra
  (Gallery / Music), Settings. Focused rows turn pink with a white-outlined
  black label, a right-side arrow and a 4 px pink underline; submenus are
  bottom-aligned with their parent. Quit was removed; right-click returns to
  the Press Start stage. Music-room rows are single-line.
- **Load/save menu (2026-12-01, first pass):** procedural pink/blue diamond
  lattice backgrounds (a 128 px tile with 16 px diamonds, pre-tiled to
  1280x1024 and scrolled diagonally by 128 px over 5 s with absolute float
  positions, so it is smooth and never shows a sheet edge), a file detail panel
  (number, screenshot, NO FILE) and an 8-slot page list whose hovered row uses
  the theme accent (pink Save / blue Load), with Prev/Next and Back. The Save
  list uses `FileSave` and the Load list `FileLoad(confirm=False)`: the earlier
  `FileAction` loaded when a slot existed but **saved into empty ones**, so
  clicking blank rows in Load wrote saves. Rows are forced `sensitive True` so
  empty slots can still be highlighted (an empty `FileLoad` is a no-op), and the
  hover look comes from the button's own state (`hover_color` /
  `hover_background`), not a screen variable — `SetScreenVariable` in a `use`d
  screen did not stick, which left the row white. A store-level `file_hover`
  feeds the detail panel. Chapter titles (`save_name`) and the original footer
  hints still need work.
- **Choice menus (2026-12-02):** `screen choice` is a compact message window at
  the bottom centre (bottom y=426, width 220–320, 16 px answers), using the
  original A000\A001 beveled frame (`choice_frame_<color>.png`, generated by
  build.py) instead of the rounded dialogue frame. This also removes the stale
  `style window` 139 px height that made the old box huge. The focused answer
  shows the A000\A001 diamond marker (`choice_gem_<color>.png`) on both sides.
- Layout details: each 512x512 frame is drawn at 1:1 with its bottom-centre at
  the scripted x and y=480, applying only the scripted `ChrSclAuto` scale.
  Positions come from `ChrPos0`/`ChrPos0Auto`; a character shown without
  one defaults to x=320. Overlap and off-screen cropping follow the script.

## Next steps (in order)
1. ~~Implement image pipeline~~ **DONE** (CPS, TIM2, ogdt, convert_images).
2. ~~Map the `scr_*` VM statically~~ **DONE (core)**. Opcode jump table at
   `0x30a340`; per-opcode operand lengths verified; text records are 4-word
   `(ptr, 0, 0, index)` tuples; blocks are 4 programs x 18 in `memories_sadr`.
   `sc0101` = program 1 block 0 (`0x4d7c80`, file `0x4680`) and parses cleanly to
   `0x6cec` (424 commands, 308 text records).
3. ~~Backgrounds~~ **DONE**. `LOC_MMM_BG_R00` maps CG id -> `(offset, size)` into
   `A000\A014.`; `tools/cg_extract.py` decodes all 342 images. `op 0x02` and
   `op 0x2e` carry the CG id.
4. ~~JSON IR + Ren'Py mapper~~ **DONE for text + backgrounds**. `decode_scripts.py`
   emits `nodes`; `render_renpy.py` emits `scene`/dialogue/`pause` in order.
5. ~~Choices/conditionals~~ **DONE**. `op 0x00/0x01/0x36/0x6f` are decoded and
   rendered as Ren'Py `menu` blocks; program 1 contains 14 menus.
6. ~~Full story decode~~ **DONE**. All 18 blocks of program 1 decode without
   unknown opcodes; `tools/build_game.py` generates 18 scenes, 5,112 dialogue
   lines (36,616 words), 14 menus, and merged character definitions. Gotos that
   cross a block's string pool are handled by resuming at the next `op 0x08`.
7. ~~BGM~~ **DONE (synthesis)**. BGM is sequenced Sony CSL **HD/SQ/BD**
   (`gorP/tesS/lpmS/igaV` + `idiM` + VAG bank), played by `MODMIDI`/`MODHSYN`.
   `tools/iecs.py` parses all three and synthesises notes through the game's
   programs; `tools/render_bgm.py` renders the used tracks to OGG. `op 0x13`
   plays, `op 0x14` stops. Format notes: `docs/bgm.md`. The ADSR/LFO are
   approximated, and the intro+loop file is looped whole.
8. ~~Character sprites~~ **DONE (extraction + display)**. `op 0x04/0x05` carry a
   global sprite index resolved through `stand_brc` (body -> `A018`) and
   `LOC_KUTI_R00` (mouth -> `A01A`); `tools/sprite_extract.py` +
   `tools/sprite_compose.py` produce `char_NNNN_0/1.png`.  The mouth offset is
   **computed per sprite** (it varies by character/pose), not fixed.  Rendered
   as `show expression "char_NNNN_0" as char<id>`, with positions from
   `ChrPos0`/`ChrPos0Auto`.
9. ~~Voice lines~~ **DONE (extraction + playback)**. `op 0x0d operand[1]` is the
   voice id; `CDXA_Play2` -> `TBL_A980` -> `A980`..`A983`.  The 0x20-byte voice
   header's first u32 is the SPU2 pitch `0x0eb3` (= 44100 Hz on the 48 kHz
   base).  Blocks are **2 header bytes + 14 data bytes** (28 samples); treating
   them as 1 header + 15 data shifts the nibble stream and adds artifacts.
   `tools/voice_extract.py` writes OGG/WAV; the renderer emits `voice` and a
   `mouth_flap()` displayable that animates the mouth while the voice plays.
10. ~~Simple custom load/save menu~~ **DONE**. `game/screens.rpy` provides a
    title screen and a save/load grid using `A000\A013` as the backdrop and
    Ren'Py's `FileAction` / `FileScreenshot`; `_game_menu_screen` opens it on
    right-click.
11. **Remaining**: `ChrDspw` mode-specific motion, lip-sync timing from
    `LOC_RSYNC_R00` (currently a fixed ~12 Hz `MouthFlap`), and the IECS BGM
    synthesiser fidelity.  Character placement follows the ISO: the 512x512
    frame is drawn 1:1 with its bottom-centre at the scripted x and y=480, and
    the scripted `ChrSclAuto`/`ChrScln` scale is the only scaling applied.
    Initial positions come from `ChrPos0`/`ChrPos0Auto`; characters shown
    without one default to 320 until the block positions them.  `ChrPri` now
    supplies the scripted per-slot draw order (rank 0 is nearest); the speaker
    fallback (`zorder 1` while everyone else is 0) only runs when a scene never
    issues `ChrPri`.  `op 0x0d` operand 0 is the speaker id (3=Reu, 5=Hitoe,
    7=Tae, 9=Ryo, 6=Motomi, 10=Kyohei, 4=Lease, 2=Kyosuke), mapped to a sprite
    through `render_renpy.speaker_maps` (votes over all decoded scenes; sprites
    with a clear majority only) and, for sprites shared between characters,
    through the slot's recent sprite history inside the scene.
12. **Script-command gaps — use `docs/ignored-commands.md` as the memory aid.**
    It is the authoritative, importance-ordered list of opcodes
    `render_renpy.py` still ignores (currently led by `0x07 TitleFlagManage`,
    voice stopping (`0x12`) and the card-game display commands; `0x30 IfMmm`,
    `0x48 JEqu`, `0x55 Jlbig`, the character sprite commands and the effect
    commands are now rendered). Maintain it whenever the renderer
    changes:
    - when an opcode gets a branch, remove or re-rank its row;
    - when a new ignored command or unknown opcode is found, add its opcode,
      VM handler name, use count and visible impact;
    - refresh the counts by scanning `work/scenes/*.json` against the handlers
      in `tools/render_renpy.py`.
    Treat "all rendered" as unproven while this list still has entries above
    the low-impact bookkeeping tier.

## Legal boundary
- The ISO is a **ROM-hack of KID's copyrighted game**: KID/rightsholders own the
  original art, audio, video and engine code; the fan-hack's translation/patches may
  carry separate rights. Public release must account for both.
- Copyrighted assets (art, audio, video, script text) stay in `work/` and are gitignored.
- Public build is a converter/loader requiring the user's own legally obtained ISO.
  Do not ship the ROM-hack patch itself, extracted assets, or translated script text.
- `malucard/kidfile` has no license: use only as a local dev oracle, never distribute.
