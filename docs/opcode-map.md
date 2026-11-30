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

Unused/noop opcodes observed in the table include `0x0e`, `0x19-0x1d`, `0x1f-0x28`, `0x60`, `0x62-0x6b`, `0x5b`, `0x5f`, `0x72+`. Exact operand counts for every handler still need verification from `scr_adrIndex` reads/writes.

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
