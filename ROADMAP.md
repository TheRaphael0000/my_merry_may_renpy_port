# Roadmap

Status of the My Merry May PC port. The opening and main story are playable;
the remaining work is mostly about connecting every scene, non-voice audio and
the original title/pause shell.

## Scope

Core gameplay: backgrounds, script, choices/branching, character sprites,
voicelines, scene flow, and a custom load/save menu matching the original
layout using ISO art. The original game's complex menus are out of scope,
except the title screen, pause shell and load/save layout in M5/M8.

## Current state

- [x] ISO parsing/inventory and one-shot build (`build.py`).
- [x] Image decoders (CPS + TIM2/ogdt); 342 background CGs.
- [x] Script VM: all 8 programmes decoded (114 scenes, 31,641 dialogue
      blocks, 58 menus).
- [x] ADV/NVL text modes, choices, labels/gotos.
- [x] Character sprites (507 indices / 1,014 frames) with per-sprite mouth
      alignment.
- [x] Voicelines (3,179) decoded from SPU2 ADPCM to OGG at 44.1 kHz.
- [x] Lip-sync while a voice plays, driven by the original
      `LOC_RSYNC_R00` amplitude envelopes.
- [x] BGM: Sony CSL HD/SQ/BD parsed and synthesised to OGG (all 30 tracks),
      played/stopped at `op 0x13` / `op 0x14`, looping at the original CSL
      intro/loop points.
- [x] Main-menu music: BGM id 1, "Spring colors" (the game's main theme).
- [x] Music player screen (main and pause menus) to audition all 30 tracks,
      using the game's own track names; the OP (31) and ED (32) are listed too.
- [x] Optional official-CD soundtrack: Settings -> Music source can point at a
      folder of the *Sound Collection* and be toggled on/off at any time; both
      releases are detected (32-track with OP/ED at 01/32, or the 30-track
      BGM-only edition), falling back to the rendered tracks.
- [x] Original-style load/save menu: pink/blue lattice, file detail panel,
      8 slots per page and page navigation.
- [x] Original-style title screen (Press Start, logo, A240/A241 movie attract)
      and main menu (Continue/Extra submenus over the title art).
- [x] Original menu SEs (move/press/open/close) and title-start sound.
- [x] Basic VN settings: music/voice/sound volume, text speed, auto-forward,
      textbox opacity/colour and fullscreen.
- [x] CG gallery of seen event CGs (`cgf3m`), reachable from the main and pause
      menus.
- [x] Original dialogue-box position (raised off the bottom edge) and the choice
      layout (blue default window, list above the box, focused-answer diamonds).
- [x] Scripted motion: CG/background camera pans and zooms, character slides
      and scale changes, scripted fade timings, screen shake/flash.
- [x] Ren'Py 8.6.2 lint clean; launch without traceback.

## Suggested order

1. **Full read-through** and fix any crash/missing content; set
   `persistent.game_cleared` when an ending is reached. This is the core
   promise of the port and the only way to catch route/scene-flow problems.
2. **Coverage checker + clear errors** (M4): every referenced CG/BGM/voice/SE
   must exist, and missing ISO/ffmpeg input should fail with a useful message.
3. **Save/load integrity**: per-scene `save_name` titles, correct page/slot
   mapping, and loading from the pause menu.
4. **Title/NVL/save polish**: original fonts/positions, NVL page counter,
   load/save footer hints (`Start/Indicate`, `Sort/Change`, `Window Off`).
5. **Motion fidelity** (M9): camera/character moves are in; the remaining
   pieces are the `ChrDspw` mode motion, filters/`EffectMMM` and the
   closed-eyes screen blackout.
6. **Audio fidelity** (M2): SPU2 ADSR/articulation.
7. **M1 flags**: map `TitleFlagManage` if it gates routes (the 140 seen-scene
   bits may also drive the completion variant).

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
- [x] Use the original loop points: each track is split into intro and loop
      files and the loop body is queued (`render_bgm.py` writes `_intro`/`_loop`
      from the CSL markers).
- [ ] Recreate the SPU2 ADSR envelopes for closer note articulation.
- [x] Drive the mouth from `LOC_RSYNC_R00` per-voice sync data: 60 Hz u16
      amplitude envelopes from `A000\A01B` (`tools/rsync_extract.py`).

### M3 - Presentation polish

- [x] Apply `ChrSclAuto` scaling; handle `ViewBgChar` (0x3c) and display the
      `ChrDspw` (0x40) cut-in sprite in its character slot.
- [x] Refine character positions and transitions (animated slides/scales).
- [ ] Optional: save thumbnails and remaining menu art.

### M4 - Robustness

- [ ] Coverage checker: every referenced CG/BGM/voice id exists.
- [ ] Clear errors for a missing ISO/ELF/overlay or `ffmpeg`.
- [ ] Document remaining approximations.

### M5 - Original title screen and pause shell

#### Pause menu

- [x] Make the pause menu background transparent in ADV (the scene stays
      visible) while keeping the NVL backdrop during narration.
- [x] Order the buttons vertically, top to bottom: **Save, Load, Quick Save,
      Quick Load, Options, Controls, Quit Game, Back**.
- [x] Add the Controls entry (keyboard/gamepad bindings), either a simple
      Ren'Py screen or the original's control reference art.
- [x] Match the original pause-menu window size and button scale (220 px wide,
      bottom y=290, 16 px buttons).
- [x] Quit Game opens the original-style small confirmation and returns to the
      main menu on Yes.
- [x] Quick Load opens the same Yes/No confirmation popup as Quit Game.
- [x] Shrink the Quit Game popup to the reference size (220 px wide, smaller
      text/glow).
- [x] Confirmation popup uses the normal yellow menu hover colour (no glow
      sprite) and auto-sizes to its content.

#### Main menu

- [x] Restyle the started menu over the title art: left column, yellow focus
      text, a ▶ marker and a pink underline on the focused entry.
- [x] Order: New Game, Continue (Load / Quick Load / Short Cut), Extra
      (Gallery / Music), Settings; Quit removed. Right-click/Esc on the main
      menu returns to the Press Start stage and submenus close back to it.
- [x] Submenus are bottom-aligned with their parent item.
- [x] Music-room rows fit on one line.
- [ ] Match the original decorative font/line art exactly.

#### Title screen

- [x] Add a "Press Start" title screen using `cg_339_00`.
- [x] Boot with the KID publisher logo (`A000\A005`) for up to 3 s (click to
      skip) in `label splashscreen`, which Ren'Py runs before the main-menu
      music starts, so the splash is silent.
- [x] Use `cg_340_00` (the coloured variant) when `persistent.game_cleared` is
      set.
- [ ] Set `persistent.game_cleared` when an ending is reached (needs the
      title-flag/route logic).
- [x] Add the *My Merry May* logo in the top right (cropped from
      `A000\A007`) and the ©KID line at the bottom centre.
- [x] Add the blinking "PRESS START BUTTON" text; Start plays `se_00` and
      reveals the menu.
- [x] Esc/right-click on the main menu returns to the Press Start title stage.
- [x] Right-click/Esc acts as Back in most menus (pause, settings, controls,
      gallery, music, save/load, chapter select, CG viewer and confirmations);
      in-game it opens the pause menu.
- [ ] While the title video plays, overlay a smaller My Merry May logo in the
      top-right corner (the static Press Start view keeps the full-size logo).
- [ ] Match the original title font/positions exactly.
- [x] After a delay, play the original title/opening movie: the "CG overlay"
      animation is the 110 s A240 MPEG-2 movie (104.4 s A241 for the cleared
      variant), video-only. The title alternates: 1021 frames (~17.02 s) of the
      Press Start view, then the movie, then back; the menu BGM keeps playing.
- [x] Verify the idle delay and A240/A241 selection from `omemTitleRoop`
      (1021-frame timer; A241 when cleared).

### M6 - Sound design

- [x] Extract the original common SE bank (`vab_data[0]` = A040/A041/A042) to
      15 OGG one-shots (`tools/se_extract.py`).
- [x] Use the confirmed assignments: title Start `se_00`, cursor move `se_04`,
      button press `se_05`, pause open `se_06`, menu close `se_08`.
- [x] Remove the end-of-sample pop: trim the VAG end-marker frame (which
      decodes to a DC block) and apply short edge fades.
- [x] Play `se_00` when Start is pressed on the Press Start screen.
- [ ] Wire 0x8200 (cancel/back) and 0x8380 (error/blocked) as distinct SEs if
      the port needs them beyond the close/back sound.

### M7 - Playtest fixes

#### Textbox

- [x] Give the textbox a fixed size and position; it never grows, shrinks or
      moves between lines (584x139 at x=28, top y=308).
- [x] Paginate overlong text into pages that fit the fixed box (200-character
      pages on word boundaries).
- [x] Put the speaker's name on the first line, inline and quoted:
      `Hitoe: "First off, ..."`.
- [x] Add the original bouncing click-to-continue cursor: every ADV character
      uses `ctc=adv_cursor_ctc, ctc_position="nestled-close"`, so the A000\A001
      diamond appears immediately after the last character of a finished line,
      spinning through its three frames and bobbing 2x3 px. The same displayable
      is the NVL bottom-right marker and sits on both sides of the focused choice
      answer; the art is baked per window colour by `build.py`.
- [x] Match the reference textbox position/padding (18, 12).

#### NVL narration

- [x] Match the original NVL backdrop: a semi-transparent dark layer over the
      scene (`#00000099`), with the scene still visible.
- [x] Match the original NVL typography: size 20, line spacing 4, kerning 1,
      left/top margins and a soft shadow (reduced after text overflowed).
- [x] Add the small advance marker at the bottom-right.
- [ ] Add the page indicator at the bottom-left (needs a reliable NVL page
      counter).
- [x] Keep NVL pages paginated (a screen of text, wait, next page); each
      paragraph appears after a 0.8 s pause, with the last paragraph waiting
      for a click. A whole page is a single say, so the screen never blinks.
- [ ] Fade each NVL paragraph in individually without a whole-screen
      transition (the per-entry fade currently blinks the page).

#### Choice selection

- [x] Compact ISO-style window: bottom centre at y=426, 220–320 px wide,
      16 px answers, using the original `A000\A001` beveled frame (the old
      screen inherited the 139 px `style window` height and was too large).
- [ ] Gray out choices that were already picked in an earlier playthrough
      (track chosen options persistently; the original shows them grey).
- [x] Use a selection icon from the correct `A000\A001` element (the top
      diamond); verify by eye — the exact marker may still need a swap.

#### Settings menu

- [x] Lay the settings out in two columns: labels on the left, sliders/values
      aligned in a right-hand column (grid layout).
- [ ] Add a font selection setting: persist the chosen font and apply it to
      dialogue, menus and the title screen (include the original game font as an
      option once it is extracted/implemented).

#### Character sprites

- [x] Crossfade when a character changes sprite/expression (`with Dissolve(0.15)`).
- [x] Draw character frames exactly as the ISO does: 1:1 with the bottom-centre
      at the scripted x and y=480, plus the scripted `ChrSclAuto` scale. No
      content-based rescaling, spreading or automatic shrinking.

#### Game CG

- [x] Do not fall back to `cg_000_00` when the script uses id 0; fade to black
      instead.
- [x] Apply the CG zoom values: `op 0x2E`'s UV rectangle is cropped and scaled
      to the screen (`zoom = 640 / uv_width`).

### M8 - Original load/save menu design

Match the reference `load_menu.png` / `save_menu.png` (and the existing
`A000\A013`/`A00C`/`A00D` menu art):

- [x] Patterned backdrop: generated pink diamond lattice for Save and blue for
      Load (128 px tile / 16 px diamonds, pre-tiled to 1280x1024 and scrolled
      128 px over 5 s with sub-pixel positions so it is smooth and edge-free),
      with a "SAVE MENU"/"LOAD MENU" header and the current date/time.
- [x] Top detail panel: "File N", the screenshot preview and "NO FILE" for an
      empty slot.
- [x] Bottom slot list: 8 slots per page with number, title fallback and save
      time; the hovered row uses the theme accent (pink Save / blue Load) for
      its text plus a matching row tint, driven by the button's own hover state.
      Save slots use `FileSave`, load slots `FileLoad(confirm=False)` — empty
      load slots stay focusable but do nothing (the old `FileAction` saved into
      them).
- [ ] Chapter/quote save titles: set `save_name` per scene so the list matches
      the original titles.
- [x] Page navigation (Prev/Next) and Back.
- [ ] Footer hints: Start/Indicate, Sort/Change, Window Off.
- [ ] Reuse the ISO menu frames/art where available (currently procedural
      pattern + dark teal panels).

### M9 - Original motion and transitions

Reproduce the scripted movement/animation the renderer currently snaps or
ignores (the original's "movements"), using the ISO opcodes:

- [x] CG camera movements: `op 0x2E` and `BgUvSet` set the source rectangle
      (x, y, w, h) and `BgUvAuto` animates it (pan/zoom) at the scripted speed.
      The per-frame animation loops are collapsed into one ATL move.
- [x] Character-sprite movements: `ChrPos0Auto` slides and `ChrSclAuto`
      scales the artwork with the scripted frame counts (entrances/exits from
      off-screen x values included).
- [x] `ChrPos0Auto` (op 0x38): animated horizontal moves (`ChrPos0` 0x3F stays
      instant).
- [x] `ChrSclAuto` (0x3D) and `ViewBgChar` (0x3C): scale animation and the
      camera + character composition.
- [ ] `ChrDspw` (0x40): the sprite cut-in is displayed in the matching
      character slot, but its mode-specific motion/offset is still approximated.
- [ ] `CgMove` (0x10): the opcode never appears in the decoded scripts; CG
      camera moves come from `BgUvAuto`/`BgUvSet` instead.
- [x] `BgUvAuto` / `BgUvSet` / `BgUvSave` (0x31/0x6D/0x37): animated and
      instant camera rectangles; the saved rectangle is tracked (restore TBD).
- [x] Background/CG fades: `op 0x43` fades to black over its scripted frame
      count, `op 0x44` fades back in, `op 0x02` picks a type-specific
      crossfade length, and `op 0x2E`/`0x4F` crossfade the new CG over the old
      frame (including same-scene expression variants) instead of cutting.
- [ ] Screen effects: `PlusEffect` (0x15/0x16/0x70), `Yurashi` (0x17), filters
      (0x34/0x35), `EffectMMM` (0x5A). `VibMac` (0x50) shakes and the type-1
      `PlusEffect` flash are implemented; the rest still needs the filter art.
- [ ] Reproduce the original screen blackout when a character closes their
      eyes: the ISO darkens the whole screen, while the port only crossfades
      the sprite. Find the triggering sprite/effect and reproduce it.
- [x] Movies (op 0x3A): play the original A240/A241 clip with
      `renpy.movie_cutscene` (the opening uses A241).
- [x] The opening movie is silent: the MPEG clips have no audio stream. The
      original plays the CD-XA OP song, which lives in `A980\A982.` (104.5 s,
      44.1 kHz); `build.py` decodes it to `assets/bgm/op_bug.ogg` and the
      renderer plays it under the 0x3A cutscene (`movie_cutscene(...,
      stop_music=False)`, then stops it).
- [x] Scripted sound effects: `op 0x41`/`0x49` index the `vab_data` SE banks
      (31..160); `tools/se_script_extract.py` renders the used ones and the
      scenes emit `play sound` / `stop sound`.
- [ ] Verify other movie ids/cancellation and scene restore if more clips are
      found.
- [ ] Title animation (see M5) and the menu transition motion.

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
`--skip-bgm`, `--lint`, `--run` and `--build` are available. `ffmpeg` must be on
`PATH`. `--build` packages the finished game with the SDK's `distribute`
command (to `dist/` by default; `--build-dest` and `--build-package` override
the target directory and packages).
