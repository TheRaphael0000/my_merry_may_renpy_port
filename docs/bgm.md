# BGM: Sony CSL HD/SQ/BD

The game's music is sequenced, not streamed. Each track is a triplet of ISO
files in Sony's **CSL** (Component Sound Library) formats, played on the PS2 by
the `MODMIDI`/`MODHSYN` IOP modules. The port decodes the same data and
synthesises the sequence in `tools/iecs.py`.

## BGM id -> files

`op 0x13` (`oscrSoundBgmPlay`) carries the BGM id in the high half of its first
operand. The ELF holds a table at **`0x2d0c60`** with one 8-byte entry per id:

```
u16 group, u16 head, u16 sequ, u16 body
```

A file number `n` lives in folder `A%03X` (`n & 0xFFE0`) as `A%03X.`. So BGM id
*N* uses file numbers `0x40 + 3N` (Head), `0x41 + 3N` (Sequ) and `0x42 + 3N`
(Body):

| id | Head | Sequ | Body |
|---:|---|---|---|
| 0 | `A040\A040.` | `A040\A041.` | `A040\A042.` |
| 1 | `A040\A043.` | `A040\A044.` | `A040\A045.` |
| 10 | `A040\A05E.` | `A040\A05F.` | `A060\A060.` |

`oscrSoundBgmStop` (`op 0x14`) stops the current track.

## Track names

The BGM gallery keeps an id -> name table at `0x2fba60` (`{u32 id, u32 name, u32
len}` records, names in a full-width font). Id 1 is **"Spring colors"**, the
game's main theme; 2-4 are "Spring colors -living/-school/-street", 5-10 are the
characters' themes, 11-23 are colour names, 25-30 are music-box versions of the
character themes. The port uses id 1 for the main menu
(`config.main_menu_music` in `game/options.rpy`).

## Container

Every file is a chain of `IECS` chunks; both the magic and the type are stored
byte-reversed (`IECS sreV` = `SCEI Vers`). A chunk is 4-byte magic + 4-byte type
+ `u32 size` (size includes the 12-byte header). Offsets inside the index tables
count from the **chunk header** (subtract 12 to index the payload).

### Head (`.hd`)

| chunk | content |
|---|---|
| `sreV` | version |
| `daeH` | `+0x0c` hd size, `+0x10` bd size, `+0x14` Prog, `+0x18` Sset, `+0x1c` Smpl, `+0x20` Vagi |
| `igaV` | `u32 maxIndex`, `u32 offset[maxIndex+1]`, then per VAG `u32 bdOffset, u16 rate, u8 loop, u8 0xff` |
| `lpmS` | `u32 maxIndex`, offsets, then 42-byte sample records (`u16 vag`, `+0x0b` base note, `+0x0d` pan, `+0x10` volume, `+0x12` ADSR1, `+0x14` ADSR2) |
| `tesS` | `u32 maxIndex`, offsets, then `u8 velCurve, velLow, velHigh, n, u16 sample[n]` |
| `gorP` | `u32 maxIndex`, offsets, then 36-byte program headers (`u32 split offset, u8 nSplit, u8 splitSize, volume, pan, ...`) and `nSplit` 20-byte splits (`u16 sset, u8 keyLow, ...`) |

The leading `u32` of every offset-table chunk is the **maximum index**, so a
chunk holds `maxIndex + 1` records; the last record runs to the end of the
payload.

### Sequ (`.sq`)

`uqeS` holds `+0x0c` file size, `+0x14` Midi offset. `idiM` holds
`+0x0c` max index (from the chunk header) and `u32 offset[maxIndex+1]`; each
block is `u32 data offset, u16 ticks per quarter, events`. The game's files have
two blocks that are the same song with a slightly different tail; the renderer
uses block 0.

### Body (`.bd`)

Raw SPU2 ADPCM. Each 16-byte frame is **1 header byte + 1 flag byte + 14 data
bytes** (28 samples). The header is `filter << 4 | shift`; the flag byte is
`0x00` normal, `0x01` last frame, `0x02` looped normal, `0x03` loop end,
`0x04` loop start, `0x06` loop start of a looped VAG, `0x07` unplayed end
marker. A one-shot's final frame is `00 07 77 … 77` and is not played.

Decoding follows the PSX/SPU2 predictor:

```
sample = ((nibble << 12) >> shift) + ((s1*F0[f] + s2*F1[f] + 32) >> 6)
F0 = 0, 60, 115, 98, 122
F1 = 0,  0, -52, -55, -60
```

This is the same layout the verified voice decoder uses (`tools/voice_extract.py`).

## Sequence events

Sony's MIDI variant differs from SMF:

- delta times are standard variable-length;
- **note-off (`8n`) has no velocity byte**;
- a data byte with bit 7 set is masked to 7 bits and means the *next* event has
  **no delta byte**;
- running status;
- `FF 51` tempo, `FF 2F` end;
- loops are NRPN controllers: `CC99=0, CC6=id` marks a loop start and
  `CC99=1, CC6=id, CC38=n` jumps back to it (`n=0` = forever).

The port also exposes a **Music** screen (main and pause menus) listing all 30
rendered tracks with the game's names, so the menu theme can be auditioned and
changed without rebuilding.

## Rendering

`tools/render_bgm.py`:

1. reads the BGM table from the ELF and extracts the three files;
2. parses the bank and sequence, resolves every note through
   program -> split -> sample set -> sample -> VAG;
3. resamples each VAG with Catmull-Rom cubic interpolation (band-limited to the
   highest pitch it is played at) at `2^((note-base)/12) * (vag_rate / 44100)`,
   honours the loop points, and applies the sample's ADSR: attack/decay/sustain
   from the registers plus a release tail past note-off;
4. applies pitch bend (`E0`, +/-2 semitones) and CC1 vibrato (5.4 Hz, up to
   +/-0.3 semitones), pan, and the standard MIDI square-law channel volume and
   velocity curves;
5. gives programs built from one-shot samples a percussion boost (they are
   transient, so a flat gain buries them under the sustained parts);
6. mixes to 44.1 kHz stereo, normalises all tracks with one shared scale, and
   encodes OGG with `ffmpeg`.

The renderer does not reproduce MODHSYN's LFO table, filters, reverb/chorus or
the exact ADSR step curve, so articulation is approximate; pitch, samples,
arrangement, loops, bend and pan are the game's. It also renders intro + one
loop body and lets Ren'Py loop the whole file (the original would repeat only
the loop body).
