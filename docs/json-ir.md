# JSON IR

`tools/decode_scripts.py` emits a JSON representation of one script block.

```json
{
  "scene": "sc0101",
  "source": "work/iso/OLM/O1",
  "overlay_base": "0x4d3600",
  "start": "0x4680",
  "end": "0x6cec",
  "stop": "0x6cec",
  "nodes": [
    {
      "kind": "command",
      "op": 2,
      "op_name": "BgFadeOn",
      "offset": "0x470c",
      "operands": [589825, 1, 0],
      "bg_id": 1,
      "fade": 589825,
      "mode": 0
    },
    {
      "kind": "text",
      "offset": "0x46c4",
      "pointer": "0x004d3700",
      "index": 0,
      "flags": [0, 0],
      "text": "Kyosuke: \"Mmm... so noisy...\"\\k\\p"
    }
  ],
  "commands": [],
  "text": []
}
```

## Fields

- `scene`: caller-provided scene name.
- `source`: source overlay path.
- `overlay_base`: virtual address of file offset `0` (`0x4d3600` for `OLM/O1`).
- `start`, `end`: file-offset range requested.
- `stop`: offset where decoding stopped (the start of the block's string pool).
- `nodes`: everything in execution order, each tagged by `kind`.
- `commands`: the `kind == "command"` subset.
- `text`: the ordered dialogue/narration strings (backward-compatible flat list).

### Command nodes

- `op`: opcode number (`word - 0xF0000000`).
- `op_name`: best-effort name from `docs/opcode-map.md`.
- `offset`: file offset of the opcode word.
- `operands`: operand words (length from `OPCODE_LENGTHS`).
- Typed fields are added for the commands core gameplay needs:
  - `BgFadeOn`/`BgFadeOff` (`0x02`/`0x03`): `bg_id`, `fade`, `mode`.
  - `BgDispEx` (`0x2e`): `bg_id`, `bg_flags`, `uv0`, `uv1`.
  - `BgmPlay` (`0x13`): `bgm_id`, `volume`.
  - `XA` (`0x0d`): `xa_channel`, `rsync_index`.
  - `SentakuWrite` (`0x00`): `choice_slot`, `text_pointer`.
  - `SentakuDisp` (`0x01`): `choice_count`, `default_slot`.
  - `Wait` (`0x3b`): `wait_frames`.

### Text nodes

- `offset`: file offset of the four-word record.
- `pointer`: virtual address of the string.
- `index`: global dialogue line number.
- `flags`: the two unknown middle words (usually `0, 0`).
- `text`: resolved UTF-8 string, including original `\k` / `\p` markers.

## Ren'Py rendering

`tools/render_renpy.py` walks `nodes` in order and emits:

- `scene cg_NNN_00 with fade` for commands carrying `bg_id` (resolved through
  the manifest written by `tools/cg_extract.py`);
- `pause` for `Wait`;
- dialogue lines (`Speaker: "..."` becomes a `Character`, otherwise `narrator`);
- comment stubs for BGM (`IECS` sequenced audio is not rendered yet) and for
  choices (`0x00`/`0x01`), so the structure is visible without pretending to
  play audio that does not exist.

Characters and image definitions are generated into separate `.rpy` files.
Unknown commands remain in the JSON but are not emitted to Ren'Py.
