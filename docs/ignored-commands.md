# Ignored script commands (My Merry May port)

**Living checklist:** this file is the project's memory of script commands the
renderer still ignores. Keep it in sync with `tools/render_renpy.py`:

- when an opcode gets a renderer branch, remove its row or move it down;
- when a new ignored/unknown command is found, add its opcode, VM handler name,
  use count and visible impact;
- refresh the counts by scanning `work/scenes/*.json` against the handlers.

Counts are occurrences across all programmes. Opcodes without a renderer branch
are listed below; unnamed opcodes were mapped through the VM opcode jump table in
`SLPS_251.92`.

Implemented recently: `0x30 IfMmm` (standalone fallback), `0x48 JEqu`,
`0x55 Jlbig`, the character-sprite commands (`0x3E`, `0x46`, `0x4A`, `0x4E`,
`0x57`, `0x59`, `0x5C`) and the effect commands (`0x03`, `0x15`, `0x16`,
`0x34`, `0x35`, `0x45`, `0x4C`, `0x4D`, `0x54`, `0x5A`, `0x70`).

## Implemented character-sprite commands

- `0x3E ChrPri` — one rank byte per slot (high byte = slot 0). Lower rank is
  nearer the viewer (`oscrChrPri` stores `rank + 0x5f` and `ObjTblConv2`
  submits it at `0xff - priority`, so rank 0 is drawn last/on top). The ranks
  are authoritative for that scene; the speaker-front heuristic only runs in
  scenes that never issue `ChrPri`.
- `0x46 ChrErsW` — erase modes 0..9 map to slot sets `{0,1}`, `{0,2}`,
  `{1,2}` or all three. A nonzero low word is the fade length in frames; the
  port hides directly (or with a short `Dissolve`) and clears the slot state.
- `0x4A ChrCol` — applies the VM's alpha presets (level 2 = 0.75, 4/5 = 0.5,
  everything else = 1.0) to the selected slots. This covers the visible
  "dim the non-speaking character" effect; the per-slot palette byte is not
  reproduced.
- `0x4E ChrDspEx` — a close-up/cut-in in slot `high16 - 1`. The port shows it
  as that slot's sprite with `x = operand[1]`, `zoom = operand[2] / 512` and
  bottom anchor `224 + operand[3]`; the engine's separate extra object layer is
  not modelled.
- `0x57 ObjErs0` — operand 0/1/2/3 erases slots 0, 1, {0,1} or {0,1,2}.
- `0x59 ChrAnm0` — lip-sync start/stop; the port already derives the mouth
  flap from the voice envelope (`LOC_RSYNC_R00`), so this is a no-op.
- `0x5C ChrScln` — instant scale (`raw / 512`, so `0x267` = 1.201). The low
  word is a vertical offset that is currently ignored, matching the existing
  `ChrSclAuto` handling.

## Implemented effect commands

- `0x34` / `0x35 FiltIn` / `FiltOut` — a semi-transparent black `filter_overlay`
  fades in over the live scene and out again. Duration is `(low16 + 1) / 60`
  seconds. The original's mode-2 grayscale/colour conversion is not applied.
- `0x45 ViewTR` — camera + character zoom transition. The two packed operands
  are the destination viewport `(x, y, w, h)` and the last operand is the
  duration in frames; characters scale by the relative viewport change.
- `0x4D Qua` — modes 0/1 use a screen `hpunch`; modes 2/3/4 shake the addressed
  character horizontally/vertically (using the second operand as its x).
- `0x4C EffQuaSta` — starts a short screen quake.
- `0x15 PlusEffect` — starts/stops an ambient overlay: type 1 sunlight, type 2
  rain, type 3 reflection; `effect_mode == 1` or a negative duration stops it.
  `0x16` is the VM's continuation command and is a no-op here; `0x70` clears the
  ambient overlay.  The active effect lives in `mmm_effect_active` and survives
  page and block changes until one of those commands stops it.
- `0x5A EffectMMM0` — types 2, 4 and 5 all drive the engine's `mefeAme` rain
  particles; the port maps them to the persistent `effect_rain` overlay.  The
  per-type density/speed operands are not reproduced.
- `0x54 Rrnd` — operations 0 (random value) and 1 (integer division) are
  rendered for the card-game variables; operations 2..4 (card-string display
  and slide animations) are still card-game-only.
- `0x03 BgFadeOff` — the port renders background changes as scene transitions,
  so this now just consumes the command; there is no separate fade state.

The filter and weather overlays are intentionally **not** hidden at the start of
each scene label: the original keeps them in engine state until the script stops
or replaces them, so they persist across pages and block transitions.

## Still ignored

| # | Op | Handler / name | Uses | Why it matters |
|---|---|---|---|---|
| 1 | `0x07` | `TitleFlagManage` | 1,611 | Progress/system-data flags (all calls use operand 0); almost certainly Short Cut/title bookkeeping, not route branching. |
| 2 | `0x12` | `XaStop` | 147 | Stops the current CD-XA voice. Without it a voice can overrun into the next line. |
| 3 | `0x39` | `ChrPosSave` | 298 | Saves positions for later; there is no matching restore, so currently a no-op. |
| 4 | `0x4B` | `TextSave` | 126 | Saves displayed text for backlog/history; the port has no backlog. |
| 5 | `0x5E` | `QuickSave` | 147 | Original engine auto/quick-save marker; Ren'Py's own saves replace it. |
| 6 | `0x6C` | `Label` | 139 | Label metadata; it always sits immediately before `0x08 LabelDef`, which is handled. |
| 7 | `0x56` | `oscrIpCardDsp` | 14 | Card display for the block-17 minigame. |
| 8 | `0x51` / `0x52` / `0x53` | `VoSta` / `VoPly` / `VoStp` | 5 / 1 / 1 | Non-XA voice commands (start/play/stop); rare. |
| 9 | `0x54` ops 2..4 | `Rrnd` card display | 87 total | Card-string / slide animation part of the block-17 minigame. |
| 10 | `0x58` | CD-XA end check | 3 | Placeholder/odd entry in the VM table. |
| 11 | `0x5B`, `0x5F` | unnamed | 4 + 4 | Remaining minigame/object commands in the block-17/p1 game sections. |

## Notes

- `0x4F CgDsp` is **not** listed as ignored: although it has no explicit branch,
  it carries `bg_id` and is handled by the generic background/CG path.
- `0x0F CgDisp`, `0x10 CgMove`, `0x0C ChrBothDisp`, `0x17 YurashiOnly`,
  `0x1E MendInit`, `0x2B CharBothClear` and `0x2D GetRnd` exist in the VM but
  are not used by these eight programmes.
- `0x48 JEqu` mode 1 (7 unresolved targets, 9 uses total) is emitted as a
  comment until its subroutine/return behaviour is confirmed; `0x55 Jlbig` is
  fully rendered.
- The biggest remaining functional gap is `0x07` as progress metadata, followed
  by voice stopping (`0x12`) and the unported card-game display commands.
