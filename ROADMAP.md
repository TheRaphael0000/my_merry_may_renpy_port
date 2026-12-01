# Roadmap

Status of the My Merry May PC port. The opening and main story are playable;
the remaining work is mostly about connecting every scene, non-voice audio and
the original title/pause shell.

## Scope

Core gameplay: backgrounds, script, choices/branching, character sprites,
voicelines, scene flow, and a simple custom load/save menu using ISO art.
The original game's complex menus are out of scope, except the title screen and
pause-menu shell described in M5.

## Current state

- [x] ISO parsing/inventory and one-shot build (`build.py`).
- [x] Image decoders (CPS + TIM2/ogdt); 342 background CGs.
- [x] Script VM: O0 opening + O1 story, 36 scenes, 9,539 lines, 25 menus.
- [x] ADV/NVL text modes, choices, labels/gotos.
- [x] Character sprites (507 indices / 1,014 frames) with per-sprite mouth
      alignment.
- [x] Voicelines (3,179) decoded from SPU2 ADPCM to OGG at 44.1 kHz.
- [x] Mouth flap while a voice plays.
- [x] BGM: Sony CSL HD/SQ/BD parsed and synthesised to OGG (all 30 tracks),
      played/stopped at `op 0x13` / `op 0x14`.
- [x] Main-menu music: BGM id 1, "Spring colors" (the game's main theme).
- [x] Music player screen (main and pause menus) to audition all 30 tracks,
      using the game's own track names.
- [x] Simple custom load/save menu (`A000\A013` backdrop).
- [x] Basic VN settings: music/voice/sound volume, text speed, auto-forward,
      textbox opacity/colour and fullscreen.
- [x] CG gallery of seen event CGs (`cgf3m`), reachable from the main and pause
      menus.
- [x] Original dialogue-box position (raised off the bottom edge) and the choice
      layout (blue default window, list above the box, focused-answer diamonds).
- [x] Ren'Py 8.6.2 lint clean; launch without traceback.

## Milestones

### M1 - Full story connectivity

- [x] Build a global address -> `(programme, block)` map for `SetScript`
      (op 0x06), including cross-programme/overlay targets (e.g. O0 -> O1).
- [x] Emit `jump` to the target scene label instead of `return`.
- [x] Decode `O2`-`O7` and add their scenes to the map (114 scenes total).
- [x] Script variables (`op 0x0a`) and conditional jumps (`0x32`/`0x6e`/`0x71`)
      so animation loops and routes run.
- [ ] Verify a full read-through from the opening to an ending.
- [ ] Map `TitleFlagManage` (`op 0x07`) flags if they gate routes.

### M2 - Audio

- [x] CSL HD/SQ/BD parser + VAG ADPCM synthesiser -> OGG (`tools/iecs.py`,
      `tools/render_bgm.py`).
- [x] Play/stop BGM at `op 0x13` / `op 0x14`.
- [ ] Use the original loop points (intro + loop body) instead of looping the
      whole rendered file.
- [ ] Recreate the SPU2 ADSR envelopes for closer note articulation.
- [ ] Drive the mouth from `LOC_RSYNC_R00` per-voice sync data instead of the
      fixed ~12 Hz flap.

### M3 - Presentation polish

- [ ] Apply `ChrSclAuto` scaling; handle `ChrDspw` (0x40) and
      `ViewBgChar` (0x3c).
- [ ] Refine character positions and transitions.
- [ ] Optional: save thumbnails and remaining menu art.

### M4 - Robustness

- [ ] Coverage checker: every referenced CG/BGM/voice id exists.
- [ ] Clear errors for a missing ISO/ELF/overlay or `ffmpeg`.
- [ ] Document remaining approximations.

### M5 - Original title screen and pause shell

#### Pause menu

- [x] Make the pause menu background transparent (keep the current scene visible
      behind it; remove the dark full-screen backdrop).
- [x] Order the buttons vertically, top to bottom: **Save, Load, Quick Save,
      Quick Load, Options, Controls, Quit Game, Back**.
- [x] Add the Controls entry (keyboard/gamepad bindings), either a simple
      Ren'Py screen or the original's control reference art.
- [x] Match the original pause-menu window size and button scale (220 px wide,
      bottom y=290, 16 px buttons).
- [x] Quit Game opens the original-style small confirmation and returns to the
      main menu on Yes.

#### Title screen

- [x] Add a "Press Start" title screen using `cg_339_00`.
- [x] Use `cg_340_00` (the coloured variant) when `persistent.game_cleared` is
      set.
- [ ] Set `persistent.game_cleared` when an ending is reached (needs the
      title-flag/route logic).
- [x] Add the *My Merry May* logo in the top right (cropped from
      `A000\A007`) and the ©KID line at the bottom centre.
- [x] Add the blinking "PRESS START BUTTON" text; Start plays `se_00` and
      reveals the menu.
- [ ] Match the original title font/positions exactly.
- [ ] After a delay, transition into the animated title: multiple CGs layered
      as overlays, using `cg_331_00`..`cg_338_00`. Reverse-engineer the exact
      order, timing, layering and transitions from the original code and
      reproduce the sequence.

### M6 - Sound design

- [x] Extract the original common SE bank (`vab_data[0]` = A040/A041/A042) to
      15 OGG one-shots (`tools/se_extract.py`).
- [x] Use the confirmed assignments: title Start `se_00`, cursor move `se_04`,
      button press `se_05`, pause open `se_06`, menu close `se_08`.
- [x] Remove the end-of-sample pop: trim the VAG end-marker frame (which
      decodes to a DC block) and apply short edge fades.
- [ ] Play `se_00` when Start is pressed on the new title screen (screen not
      built yet).
- [ ] Wire 0x8200 (cancel/back) and 0x8380 (error/blocked) as distinct SEs if
      the port needs them beyond the close/back sound.

### M7 - Playtest fixes

#### Textbox

- [ ] Give the textbox a fixed size and position; it must never grow, shrink or
      move between lines. Reference `standard_text_box.png`: about 584x139 at
      x≈27, top y≈308 (raise/adjust the current 600x85 window).
- [ ] Paginate overlong text into pages that fit the fixed box (the original
      shows one page, waits for input, then shows the next) instead of letting
      the window grow.
- [ ] Put the speaker's name on the first line, inline before the dialogue and
      quoted: `Hitoe: "First off, ..."` instead of a separate name line above
      the text (see `standard_text_box_with_character.png`).
- [ ] Match the exact textbox position/padding from the two standard-textbox
      screenshots.

#### Choice selection

- [ ] Match the reference window size: about 387x76 at 640x480 for two answers
      (see the choice screenshot), instead of the current 380-wide/auto layout.
- [ ] Use the correct selection icon. The current one (cropped from
      `A000\A001`) is wrong; find the icon the original draws beside the
      focused answer and reproduce it.

#### Character sprites

- [ ] Crossfade when a character changes sprite/expression instead of swapping
      instantly.
- [ ] Sprites are too small: increase the drawn scale to match the original
      (the reference character fills most of the screen height; the current
      0.75 scale is too short).

#### Game CG

- [ ] Do not fall back to `cg_000_00` when a scene has no CG; show nothing /
      keep the previous state instead.
- [ ] Apply the CG zoom values from the script (carried by `op 0x02`/`0x2e`)
      instead of always drawing the CG at 1:1.

## Technical notes

- Overlays: `prog_read(n)` loads `cdrom0:\OLM\O%x.;1`; `O0` is the prologue,
  `O1` the main story. Block tables are in `memories_sadr` (`0x2d44d0`).
- Script: opcodes are `0xF0000000 + op`; text records are 4-word
  `(ptr, 0, 0, index)` tuples; labels are `op 0x08`, gotos `0x0b`/`0x2c`/`0x6f`.
- Text modes: `op 0x33` (`sdWndDisp`) `0` = NVL (full-screen), `1` = ADV.
- Backgrounds: `LOC_MMM_BG_R00` -> `A000\A014.`.
- Sprites: `stand_brc` -> `A018` (body), `LOC_KUTI_R00` -> `A01A` (mouth).
- Voices: `CDXA_Play2` -> `TBL_A980` -> `A980`..`A983`; 2 header bytes + 14
  data bytes per block, 44.1 kHz.
- BGM: `op 0x13` id -> table at `0x2d0c60` -> HD/SQ/BD triplet
  (`A%03X`, numbers `0x40 + 3N`..`0x42 + 3N`); see `docs/bgm.md`.
- See `docs/opcode-map.md` for the full opcode and format details.

## Build

```powershell
python build.py --iso MyMerryMay_EN.iso
```

`--reuse-assets` skips re-extraction; `--programs`, `--skip-voices`,
`--skip-bgm`, `--lint` and `--run` are available. `ffmpeg` must be on `PATH`.
