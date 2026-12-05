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

Implemented recently: `0x30 IfMmm` (standalone fallback), `0x48 JEqu` and
`0x55 Jlbig` conditional jumps are now decoded and rendered.

| # | Op | Handler / name | Uses | Why it matters |
|---|---|---|---|---|
| 1 | `0x07` | `TitleFlagManage` | 1,611 | Progress/system-data flags (all calls use operand 0); almost certainly Short Cut/title bookkeeping, not route branching. |
| 2 | `0x46` | `ChrErsW` | 65 | Erases character/window work; ignoring can leave stale sprites or text. |
| 3 | `0x3E` | `ChrPri` | 49 | Explicit character draw priority/z-order; this is the clean fix for wrong overlap order in multi-character shots. |
| 4 | `0x4A` | `ChrCol` | 430 | Character colour/tint (e.g. dimming non-speakers). Purely visual but frequent. |
| 5 | `0x45` | `oscrViewTR` | 258 | Skip-aware timed view transition/wait; affects pacing and some view changes. |
| 6 | `0x34` / `0x35` | `oscrFiltIn` | 137 + 138 | Filter/fade transitions in/out; visual transitions currently fall back to the generic bg crossfade. |
| 7 | `0x03` | `oscrBGFade` (fade-off) | 107 | The fade-off half of `0x02`; the bg handler only processes ops carrying `bg_id`, so these are skipped. |
| 8 | `0x4D` | `oscrQua` | 91 | Quake/vibration-style effect. |
| 9 | `0x54` | `oscrRrnd` | 87 | Random number generation for the block-17 card game. |
| 10 | `0x16` | `oscrPlusEffect` | 82 | Additional screen effect variant (`0x15` is handled, this one is not). |
| 11 | `0x5A` | `oscrEffectMMM0` | 79 | Effect command. |
| 12 | `0x5C` | `oscrChrScln` | 6 | Instant scale (non-animated `ChrSclAuto`); those sprites keep their previous size. |
| 13 | `0x4E` | `ChrDspEx` | 8 | Extra character-display mode (cut-ins/alternate layouts); high visual impact per use. |
| 14 | `0x59` | `oscrChrAnm0` | 4 | Character animation. |
| 15 | `0x4C` | `EffQuaSta` | 5 | Effect/quake start. |
| 16 | `0x70` | `oscrPlusEffect` | 18 | Effect variant. |
| 17 | `0x57` | `oscrObjErs0` | 23 | Erase object. |
| 18 | `0x56` | `oscrIpCardDsp` | 14 | Card display for the block-17 minigame. |
| 19 | `0x12` | `XaStop` | 147 | Stops the current CD-XA voice. Without it a voice can overrun into the next line. |
| 20 | `0x51` / `0x52` / `0x53` | `VoSta` / `VoPly` / `VoStp` | 5 / 1 / 1 | Non-XA voice commands (start/play/stop); rare. |
| 21 | `0x39` | `ChrPosSave` | 298 | Saves positions for later; there is no matching restore, so currently a no-op. |
| 22 | `0x4B` | `TextSave` | 126 | Saves displayed text for backlog/history; the port has no backlog. |
| 23 | `0x5E` | `QuickSave` | 147 | Original engine auto/quick-save marker; Ren'Py's own saves replace it. |
| 24 | `0x6C` | `Label` | 139 | Label metadata; it always sits immediately before `0x08 LabelDef`, which is handled. |
| 25 | `0x58` | CD-XA end check | 3 | Placeholder/odd entry in the VM table. |
| 26 | `0x5B`, `0x5F` | unnamed | 4 + 4 | Remaining minigame/object commands in the block-17/p1 game sections. |

## Notes

- `0x4F CgDsp` is **not** listed as ignored: although it has no explicit branch,
  it carries `bg_id` and is handled by the generic background/CG path.
- `0x0F CgDisp`, `0x10 CgMove`, `0x0C ChrBothDisp`, `0x17 YurashiOnly`,
  `0x1E MendInit`, `0x2B CharBothClear` and `0x2D GetRnd` exist in the VM but
  are not used by these eight programmes.
- `0x48 JEqu` mode 1 (7 unresolved targets, 9 uses total) and `0x55 Jlbig` are
  rendered; `JEqu` mode 1 is emitted as a comment until its subroutine/return
  behaviour is confirmed.
- The biggest remaining functional gap is `0x07` as progress metadata, followed
  by the character erase/priority/colour commands for multi-character shots.
