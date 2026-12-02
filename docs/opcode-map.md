# PS2 script VM opcode map

## Source of truth

The command dispatcher is `oscrExeCommand` in `SLPS_251.92` at `0x182970`.

- Script array global: `scr_adr` at `0x30d19c`.
- Word index global: `scr_adrIndex` at `0x30d198`.
- Instruction words are **32-bit little-endian**.
- Opcode words are `0xF0000000..0xF0000071`; opcode number is `word - 0xF0000000`.
- `scr_adrIndex` advances by whole words, not bytes.
- Operands are separate 32-bit words following the opcode.
- Non-opcode operands include signed/unsigned integers, bit flags, and pointers into loaded overlay/memory.
- Dispatch table: `0x30a340`, 114 entries, one function pointer per opcode.
- Noop target: `0x183e94`.
- `oscrExeCommand` calls the selected handler; handlers read `scr_adr` and `scr_adrIndex`.
- Unknown/unused opcodes are preserved by `tools/decode_scripts.py`.

## Known opcode mapping

| Op | Word | Handler / effect | Notes |
|---:|---|---|---|
| `0x00` | `0xF0000000` | `oscrSentakuWrite` | choice write |
| `0x01` | `0xF0000001` | `SentakuDisp` | choice display |
| `0x02` | `0xF0000002` | `oscrBGFade` | background fade variant |
| `0x03` | `0xF0000003` | `oscrBGFade` | background fade variant |
| `0x04` | `0xF0000004` | `oscrCharDisp` | character display, `a1=1` |
| `0x05` | `0xF0000005` | `oscrCharDisp` | character display, `a1=0` |
| `0x06` | `0xF0000006` | `oscrSetScript` | switch script |
| `0x07` | `0xF0000007` | inline | command used in scene 0101 |
| `0x08` | `0xF0000008` | inline | command used in scene 0101 |
| `0x09` | `0xF0000009` | `oscrIfCalc` | conditional calculation |
| `0x0a` | `0xF000000a` | `oscrHensuuSet` | variable set |
| `0x0b` | `0xF000000b` | `oscrGotoLvl` | goto |
| `0x0c` | `0xF000000c` | `oscrChrBothDisp` | character display |
| `0x0d` | `0xF000000d` | `oscrXA` | voice/CDXA |
| `0x0f` | `0xF000000f` | `oscrCgDisp` | CG display |
| `0x10` | `0xF0000010` | `oscrCgMove` | CG move |
| `0x11` | `0xF0000011` | `oscrSetScript` | after CDXA / top-address handling |
| `0x12` | `0xF0000012` | `oscrTitleFlagManage` | title flag |
| `0x13` | `0xF0000013` | `oscrSoundBgmPlay` | BGM play |
| `0x14` | `0xF0000014` | BGM stop/volume | `CDXA_PlayIsEnd`, `SetVolume`, `StopFixSE` |
| `0x15` | `0xF0000015` | `oscrPlusEffect` | effect |
| `0x16` | `0xF0000016` | `oscrPlusEffect` | effect |
| `0x17` | `0xF0000017` | `oscrYurashiOnly` | effect |
| `0x18` | `0xF0000018` | `oscrSetScript` | after CDXA end |
| `0x29` | `0xF0000029` | CDXA/vab | `CDXA_PlayIsEnd`, `vab_set2` |
| `0x2a` | `0xF000002a` | CDXA stop / `StopFixSE` | audio |
| `0x2b` | `0xF000002b` | `oscrCharBothClear` | character clear |
| `0x2c` | `0xF000002c` | `oscrGotoLvl` | goto |
| `0x2d` | `0xF000002d` | `oscrGetRnd` | random |
| `0x2e` | `0xF000002e` | `oscrBgDispEx` | background |
| `0x2f` | `0xF000002f` | `oscrMmmWait2` | wait |
| `0x30` | `0xF0000030` | `oscrIfMmm` | conditional |
| `0x31` | `0xF0000031` | `oscrBgUvAuto` | background UV |
| `0x32` | `0xF0000032` | `oscrJnequ` | conditional jump |
| `0x33` | `0xF0000033` | `sdWndDisp` | window display |
| `0x34` | `0xF0000034` | `oscrFiltIn` | filter |
| `0x35` | `0xF0000035` | `oscrFiltIn` | filter |
| `0x36` | `0xF0000036` | `oscrSwitchCheck` | switch |
| `0x37` | `0xF0000037` | `oscrBgUvSave` | background UV |
| `0x38` | `0xF0000038` | `oscrChrPos0Auto` | character position |
| `0x39` | `0xF0000039` | `oscrChrPosSave` | character position |
| `0x3a` | `0xF000003a` | `MoviePlay` | after `StopFixSE`, `MovieTexIni` |
| `0x3b` | `0xF000003b` | `oscrWait` | wait |
| `0x3c` | `0xF000003c` | `oscrViewBgChar` | view background + character |
| `0x3d` | `0xF000003d` | `oscrChrSclAuto` | character scale |
| `0x3e` | `0xF000003e` | `oscrChrPri` | character priority |
| `0x3f` | `0xF000003f` | `oscrChrPos0` | character position |
| `0x40` | `0xF0000040` | `oscrChrDspw` | character display |
| `0x41` | `0xF0000041` | `oscrSeSta` | sound effect start |
| `0x42` | `0xF0000042` | `scrSeStp` | sound effect stop |
| `0x43` | `0xF0000043` | `oscrFadeOut` | fade out variant |
| `0x44` | `0xF0000044` | `oscrFadeOut` | fade out variant |
| `0x45` | `0xF0000045` | `oscrViewTR` | view/transition |
| `0x46` | `0xF0000046` | `oscrChrErsW` | character erase |
| `0x47` | `0xF0000047` | `oscrChrDspt` | character display |
| `0x48` | `0xF0000048` | `oscrJEqu` | conditional jump |
| `0x49` | `0xF0000049` | `oscrSeSta` | sound effect start |
| `0x4a` | `0xF000004a` | `oscrChrCol` | character color |
| `0x4b` | `0xF000004b` | font load / `strcpy` | `fontsys_readold`, `strcpy` |
| `0x4c` | `0xF000004c` | `oscrEffQuaSta` | effect |
| `0x4d` | `0xF000004d` | `oscrQua` | effect |
| `0x4e` | `0xF000004e` | `oscrChrDspEx` | character display |
| `0x4f` | `0xF000004f` | `oscrCgDsp` | CG display |
| `0x50` | `0xF0000050` | `oscrVibMac` | vibration |
| `0x51` | `0xF0000051` | `oscrVoSta` | voice start |
| `0x52` | `0xF0000052` | `oscrVoPly` | voice play |
| `0x53` | `0xF0000053` | `oscrVoStp` | voice stop |
| `0x54` | `0xF0000054` | `oscrRrnd` | random |
| `0x55` | `0xF0000055` | `oscrJlbig` | conditional jump |
| `0x56` | `0xF0000056` | `oscrIpCardDsp` | card display |
| `0x57` | `0xF0000057` | `oscrObjErs0` | object erase |
| `0x58` | `0xF0000058` | `CDXA_PlayIsEnd` | CDXA wait |
| `0x59` | `0xF0000059` | `oscrChrAnm0` | character animation |
| `0x5a` | `0xF000005a` | `oscrEffectMMM0` | effect |
| `0x5c` | `0xF000005c` | `oscrChrScln` | character scale |
| `0x5d` | `0xF000005d` | `oscrChrScrnSave` | character screen save |
| `0x5e` | `0xF000005e` | `oscrQuickSave` | quick save |
| `0x61` | `0xF0000061` | `oscrEos` | end |
| `0x6c` | `0xF000006c` | `oscrGotoLvl` | goto |
| `0x6d` | `0xF000006d` | `oscrBgUvSet` | background UV |
| `0x6e` | `0xF000006e` | `oscrIfNotZero` | conditional |
| `0x6f` | `0xF000006f` | `oscrGotoLvl` | goto |
| `0x70` | `0xF0000070` | `oscrPlusEffect` | effect |
| `0x71` | `0xF0000071` | `oscrIfZero` | conditional |

Unused/noop opcodes observed in the table include `0x0e`, `0x19-0x1d`, `0x1f-0x28`, `0x60`, `0x62-0x6b`, `0x5b`, `0x5f`, `0x72+`.

## Operand lengths (verified 2026-11-30)

Each handler advances `scr_adrIndex` by a fixed number of words.  That count
(the opcode word plus its operands) was read from every handler in the jump
table and then cross-checked by requiring a clean linear parse of scene 0101
(`0x4680..0x6CEC`).  The table lives in `OPCODE_LENGTHS` in
`tools/decode_scripts.py`.

```text
0x00:3 0x01:4 0x02:4 0x03:2 0x04:3 0x05:3 0x06:4 0x07:2 0x08:2 0x09:3
0x0a:3 0x0b:2 0x0c:2 0x0d:3 0x0f:3 0x10:2 0x12:2 0x13:2 0x14:2 0x15:4
0x16:1 0x17:4 0x1e:2 0x2b:1 0x2c:2 0x2d:2 0x2e:4 0x2f:2 0x30:4 0x31:4
0x32:3 0x33:2 0x34:2 0x35:2 0x36:2 0x37:1 0x38:4 0x39:2 0x3a:2 0x3b:2 0x3c:5
0x3d:4 0x3e:2 0x3f:4 0x40:6 0x41:3 0x42:1 0x43:3 0x44:2 0x45:1 0x46:2
0x47:7 0x48:4 0x49:3 0x4a:2 0x4b:1 0x4c:6 0x4d:2 0x4e:6 0x4f:4 0x50:2
0x51:2 0x52:3 0x53:1 0x54:3 0x55:4 0x56:4 0x57:2 0x58:1 0x59:2 0x5a:8
0x5b:2 0x5c:3 0x5d:2 0x5e:2 0x5f:2 0x61:2 0x6c:2 0x6d:5 0x6e:3 0x6f:3
0x70:2 0x71:3
```

Not yet pinned down (not present in scene 0101): `0x11`, `0x18`, `0x29`,
`0x2a`, `0x33`, `0x45`, `0x48` (`4 or 5`), `0x4d`, `0x5a`, `0x61`.  Add them
after checking their handlers if a later scene needs them.

## Stream structure: text records

`oscrExeCommand` inspects the next word before dispatch:

* `0xF0000000..0xF0000071` → opcode command;
* `0x00100000..0x7FFFFFFF` → **text record** (pointer path);
* anything else (`0`, small ints) ends the current command block.

A text record is four words:

```text
(string_ptr, unknown_a, unknown_b, line_index)
```

The pointer path (dispatch address `0x1829c0`) reads the string at
`scr_adr + (scr_adrIndex + LanguageSel) * 4` and appends it to the dialogue
buffer, then advances `scr_adrIndex` by 4.  The `line_index` is a global,
monotonically increasing dialogue line number.

## Script blocks / programs

`oscrSetScript(a0 = prog_no, a1 = scr_adr)` (opcode `0x06`, 3 operands) resets
`scr_adr` and `scr_adrIndex = 0`, switching to another block.  Block addresses
are listed in `memories_sadr` (`0x2d44d0`): 4 programs × 18 blocks, 72 bytes per
program.

Scene 0101 is **program 1, block 0**: `0x4D7C80` (`O1` file offset `0x4680`).
Program 1 block 1 starts at `0x4DD2E0` (file `0x9CE0`), which is exactly where
scene 0101's block ends.  The block's command area ends around `0x6CEC`; the
remaining bytes are the block's string pool.

The **actual opening** is a different overlay: `OLM\O0`, program 0 block 0
(`0x4D9300`, file `0x5D00`; block 1 at `0x4E5BD0`).  Its first line is
"This student dorm, carved out of part of the hill behind the school, ...".
Programme 0's 18 blocks all fit inside `O0`; `prog_read` builds the filename
`cdrom0:\OLM\O%x.;1` from the programme number, so programme 0 -> `O0`,
programme 1 -> `O1`, etc.  The port starts at `o0p0b00`.

## Control flow: labels, gotos, choices

Branching uses explicit labels rather than per-opcode jump tables:

- `op 0x08 <id>` -- **label definition**.  `oscrGotoLvl` scans for this word.
- `op 0x0b <id>` -- goto label `id`, scanning from the **start** of the block.
- `op 0x2c <id>` -- goto label `id`, scanning **forward** from the current word.
- `op 0x6f <slot> <id>` -- goto label `id`, scanning from the start; used as the
  per-choice dispatch entry.
- `op 0x36 <packed>` -- `oscrSwitchCheck`.  `packed = (variable << 16) | count`.
  It reads the selected value from `ogame_dat`, then advances over `op 0x6f`
  entries until one whose first operand matches, leaving execution there.

A choice group therefore looks like:

```text
op 0x00  slot=1  text_ptr
op 0x00  slot=2  text_ptr
op 0x01  ...                # display and wait for selection
op 0x36  0x00010002         # switch on selection, 2 cases
op 0x6f  0  2               # selection 1 -> label 2
op 0x6f  1  3               # selection 2 -> label 3
op 0x08  2                  # label 2 (selection 1 branch)
...
op 0x0b  4                  # jump to merge label
op 0x08  3                  # label 3 (selection 2 branch)
...
op 0x08  4                  # merge label
```

`tools/render_renpy.py` collapses this into a Ren'Py `menu`, emitting one
`jump <scene>_L<id>` per option.

All 18 blocks of program 1 (the story script) decode without unknown opcodes
with the length table above; blocks 0, 3, 4, 6, 7, 8, 9 and 14 contain choices.

## Text modes (ADV / NVL)

`op 0x33` (`sdWndDisp`) toggles the message window:

* `operand[0] == 0` -- hide the ADV window, i.e. **NVL** full-screen text;
* `operand[0] == 1` -- show the ADV window again.

The opening (`O0` program 0 block 0) uses NVL for the dorm prologue, then
switches back to ADV.  NVL lines carry `\FS`/`\FE` font markers (36 lines in the
prologue).  `tools/render_renpy.py` tracks the mode and emits `nvl clear` +
`nvl_narrator` for NVL lines; `game/screens.rpy` provides the `nvl` screen.

## Background pipeline (verified)

Both background commands resolve a 16-bit CG id through `LOC_MMM_BG_R00`
(`0x2f6030`, 342 entries of `(offset, size)`):

| Op | Handler | CG id |
|---:|---|---|
| `0x02` | `oscrBGFade` (`a1=1`) | `operand[1] & 0xffff` |
| `0x03` | `oscrBGFade` (`a1=0`) | `operand[1] & 0xffff` |
| `0x2e` | `oscrBgDispEx` | `operand[0] & 0xffff` |

The `(offset, size)` pair addresses the packed archive `A000\A014.`
(244,044,773 bytes).  Every entry is a CPS-compressed `ogdt` image, 640×480.
`oscrBgDispEx` additionally carries two UV rectangles (`operand[1]`,
`operand[2]`) used for pan/zoom; the decoded image itself is full-screen.

`tools/cg_extract.py` reads `LOC_MMM_BG_R00` from the ELF, slices `A014` from
the ISO, decodes each CPS/ogdt and writes `cg_NNN_00.png` plus
`manifest.json`.  Scene 0101 uses CG ids 0, 1, 23, 31, 61, 94, 116, 147, 148,
149; all 342 entries decode successfully.

## Music pipeline

Opcode `0x13` (`oscrSoundBgmPlay`) splits `operand[0]`:

* high 16 bits → BGM id;
* low 16 bits → volume.

`vab_set2(bgm_id)` indexes `vab_data` (`0x2d0c60`, 161 entries × 8 bytes):
`(vab_root, file_a, file_b, file_c)`.  `file_name_set` expands a file id as
`cdrom0:\A%.3X\A%.3X.;1` where the folder is `id & ~0x1F` and the file is
`id`.  Example: BGM 20 → id 124 → `A060\A07C.`, `A07D.`, `A07E.`.

Each track is three IECS files: a small `sreV`/`daeH` header, a medium
`sreV`/`uqeS` sequence, and a large sample bank.  This is **sequenced** audio,
not streamed, so Ren'Py cannot play it directly; rendering it requires a PS2
IECS/SPU2 synthesiser.  BGM commands are currently emitted as comments.
Scene 0101 uses BGM ids 20, 11, 7, 12.

## Character sprites (verified)

`op 0x04` (`oscrCharDisp`, on) / `op 0x05` (off) carry:

* `operand[0] & 0xffff` -- character slot id (0..3; bit 31 is a flag);
* `operand[1] & 0xffff` -- global **sprite index** (0..3037);
* `operand[1] >> 16` -- optional **centre x** for this display (signed
  16-bit); `0` means "keep the current/default position".  Examples:
  `0x3840760` = x 900, sprite 1888; `0x10000` = no x, sprite 0.

Two 3038-entry tables of `(offset, size)` map the sprite index:

| Table | Address | Archive | Contents |
|---|---|---|---|
| `stand_brc` | `0x2d4710` | `A000\A018.` (197,671,072 bytes) | body / base art, 512x512 |
| `LOC_KUTI_R00` | `0x2da620` | `A000\A01A.` (19,479,243 bytes) | mouth frames, 128x64 |

The archive sizes match the table extents exactly.  `tools/sprite_extract.py`
decodes both, and `tools/sprite_compose.py` **computes the mouth offset per
sprite** by masked template matching (frame 0 is the closed mouth baked into the
body), then overlays each 64x64 mouth frame and writes `char_NNNN_0/1.png`.  The
offset is *not* constant: it varies by character/pose, e.g. `(248, 224)` for
sprites 0-20 but `(232, 248)`, `(176, 328)` and `(256, 136)` for others.

Positions are separate commands:

* `op 0x38` (`ChrPos0Auto`) `[x_fixed, speed, char_id]` -- `x` is 16.16 fixed
  point, high 16 bits are the screen-centre x in pixels (320 = centre);
* `op 0x3f` (`ChrPos0`) `[char_id, x]` -- instant position;
* `op 0x3d` (`ChrSclAuto`) `[char_id, scale, speed]` -- the high half of
  `scale` is a 1/512 factor (`0x200` = 1.0), the low half is a pivot offset and
  the frame count is in operand 2.

The engine draws the 512x512 body with its bottom-centre at
`(x_center, 480)` (`setObjXY(object, x, 480)`), i.e. the frame left/top is
`(x - 256*scale, 480 - 512*scale)`. The mouth patch is part of the body image,
so the port composites it directly.

## Motion opcodes (verified 2026-12-02)

- `op 0x31` (`BgUvAuto`) `[xy0, wh1, frames]`: animates the background source
  rectangle from the current value toward `(x=xy0>>16, y=xy0&0xffff,
  w=wh1>>16, h=wh1&0xffff)`. The low 15 bits of the third word are the frame
  count; if bit 15 is set, the high half is an indirect variable reference.
- `op 0x6D` (`BgUvSet`) `[x, y, w, h]`: sets the source rectangle immediately.
- `op 0x37` (`BgUvSave`) saves the current rectangle (no operands).
- `op 0x2E` (`BgDispEx`) `[bg|flags, xy0, wh1]`: displays a CG and sets the
  source rectangle `(x, y, w, h)`.
- `op 0x38` (`ChrPos0Auto`) `[(x<<16)|y, speed, slot]`: slides the character
  toward `x` with `y` measured from 480; `speed` is the frame count.
- `op 0x3D` (`ChrSclAuto`) `[slot, (scale<<16)|?, frames]`: `scale/512` is the
  multiplier (`0x200` = 1.0); bit 15 of `frames` means indirect.
- `op 0x3C` (`ViewBgChar`) `[sprite|slot<<16, xy0, wh1, frames]`: moves the
  camera to the rectangle and shows the sprite in the slot.
- `op 0x40` (`ChrDspw`) `[mode, flags|sprite, x, y, unk]`: alternate sprite
  display/cut-in; the target slot is not encoded, so the port matches the
  sprite identity to an existing slot.
- `op 0x43` (`FadeOut`) `[(frames<<16)|mode, ?]`: fade to black over `frames`;
  `op 0x44` (`FadeIn`) `[frames]`: fade back in.
- `op 0x50` (`VibMac`) `[strength]`: screen shake.
- `op 0x15` (`PlusEffect`) `[type, frames, ?]`: type 1 is the white flash.
- The original animates via per-frame loops (`Wait 1` plus `0x32 Jnequ` or
  `0x30 IfMmm(..., -1)`); `render_renpy.py` collapses those bodies into a
  single ATL move using the loop count or the longest body duration.

## Voice lines (verified)

`op 0x0d` (`oscrXA`) passes `operand[1]` straight to `CDXA_Play2` and also uses
it to index `LOC_RSYNC_R00` (`0x2e0510`, 11108 entries) for lip-sync data.

`CDXA_Play2(voice_id)`:

* `group = voice_id >> 16` selects one of `A980\A980.` .. `A980\A983.`;
* `index = voice_id & 0xffff` indexes the offset table in `TBL_A980`
  (`0x2d0c20`, 16 bytes per group);
* the table value is a **2048-byte sector offset** into the packed file.

Each voice starts with a 0x20-byte header: a SPU2 pitch value `0x0eb3`
(= 44100 Hz against the 48000 Hz SPU2 base), then the length in sectors.  After
it come continuous **PS2 SPU2 ADPCM** blocks: 2 header bytes (shift/filter,
then a flags byte that is always 0) + 14 data bytes = 28 samples.  (Treating
the block as 1 header + 15 data bytes shifts the nibble stream and adds
per-frame artifacts.)  `tools/voice_extract.py` decodes them at **44100 Hz
mono** and writes OGG/WAV.

`voice_id` values `0x2b64`/`0x2b65`/`0x2b66` are "no voice" markers and are
excluded.  The story uses 1,822 distinct voices out of 1,823 ids.

## Conditional tables

`oscrIfCheck` at `0x1669d0` uses additional dispatch tables:

- `0x309f60` size `24`
- `0x309f80` size `36`
- `0x309fb0` size `28`
- `0x309fd0` size `32`

Need extract actual targets and operand layout before implementing conditionals.

## Other relevant symbols

- `oscrExe` `0x1842c0`
- `oscrSetScript` `0x1667b0`
- `oscrGetTopAdr` `0x166700`
- `oscrCharDisp` `0x16cb90`
- `oscrXA` `0x178920`
- `oscrSoundBgmPlay` `0x1827f0`
- `oscrVoPly` `0x17f3b0`
- `oscrVoSta` `0x17f2e0`
- `oscrVoStp` `0x17f460`
- `oscrQua` `0x17d370`
