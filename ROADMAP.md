# Roadmap

Status of the My Merry May PC port. The opening and main story are playable;
the remaining work is mostly about connecting every scene and non-voice audio.

## Scope

Core gameplay: backgrounds, script, choices/branching, character sprites,
voicelines, scene flow, and a simple custom load/save menu using ISO art.
The original game's complex menus are out of scope.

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
      textbox opacity and fullscreen.
- [x] CG gallery of seen event CGs (`cgf3m`), reachable from the main and pause
      menus.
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
- [ ] Optional: title/menu art and save thumbnails.

### M4 - Robustness

- [ ] Coverage checker: every referenced CG/BGM/voice id exists.
- [ ] Clear errors for a missing ISO/ELF/overlay or `ffmpeg`.
- [ ] Document remaining approximations.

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
