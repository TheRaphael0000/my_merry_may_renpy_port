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
`0x55 Jlbig`, and the character-sprite commands `0x3E ChrPri`,
`0x46 ChrErsW`, `0x4A ChrCol`, `0x4E ChrDspEx`, `0x57 ObjErs0`,
`0x59 ChrAnm0` and `0x5C ChrScln`.

## Implemented character-sprite commands

These were the group that used to leave stale sprites, wrong overlap order and
un-dimmed non-speakers. They now have renderer branches:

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

Remaining caveats: `ChrCol` blends the sprite's alpha instead of recolouring a
palette, and `ChrDspEx` replaces the slot rather than drawing on a second layer.

## Still ignored

| # | Op | Handler / name | Uses | Why it matters |
|---|---|---|---|---|
| 1 | `0x07` | `TitleFlagManage` | 1,611 | Progress/system-data flags (all calls use operand 0); almost certainly Short Cut/title bookkeeping, not route branching. |
| 2 | `0x45` | `oscrViewTR` | 258 | Skip-aware timed view transition/wait; affects pacing and some view changes. |
| 3 | `0x34` / `0x35` | `oscrFiltIn` | 137 + 138 | Filter/fade transitions in/out; visual transitions currently fall back to the generic bg crossfade. |
| 4 | `0x03` | `oscrBGFade` (fade-off) | 107 | The fade-off half of `0x02`; the bg handler only processes ops carrying `bg_id`, so these are skipped. |
| 5 | `0x4D` | `oscrQua` | 91 | Quake/vibration-style effect. |
| 6 | `0x54` | `oscrRrnd` | 87 | Random number generation for the block-17 card game. |
| 7 | `0x16` | `oscrPlusEffect` | 82 | Additional screen effect variant (`0x15` is handled, this one is not). |
| 8 | `0x5A` | `oscrEffectMMM0` | 79 | Effect command. |
| 9 | `0x4C` | `EffQuaSta` | 5 | Effect/quake start. |
| 10 | `0x70` | `oscrPlusEffect` | 18 | Effect variant. |
| 11 | `0x56` | `oscrIpCardDsp` | 14 | Card display for the block-17 minigame. |
| 12 | `0x12` | `XaStop` | 147 | Stops the current CD-XA voice. Without it a voice can overrun into the next line. |
| 13 | `0x51` / `0x52` / `0x53` | `VoSta` / `VoPly` / `VoStp` | 5 / 1 / 1 | Non-XA voice commands (start/play/stop); rare. |
| 14 | `0x39` | `ChrPosSave` | 298 | Saves positions for later; there is no matching restore, so currently a no-op. |
| 15 | `0x4B` | `TextSave` | 126 | Saves displayed text for backlog/history; the port has no backlog. |
| 16 | `0x5E` | `QuickSave` | 147 | Original engine auto/quick-save marker; Ren'Py's own saves replace it. |
| 17 | `0x6C` | `Label` | 139 | Label metadata; it always sits immediately before `0x08 LabelDef`, which is handled. |
| 18 | `0x58` | CD-XA end check | 3 | Placeholder/odd entry in the VM table. |
| 19 | `0x5B`, `0x5F` | unnamed | 4 + 4 | Remaining minigame/object commands in the block-17/p1 game sections. |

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
  by the view/filter transitions (`0x45`, `0x34`/`0x35`) and the scripted sound
  stops (`0x12`).
