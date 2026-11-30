# JSON IR

`tools/decode_scripts.py` emits conservative JSON.

```json
{
  "scene": "sc0101",
  "source": "work/iso/OLM/O1",
  "overlay_base": "0x4d3600",
  "start": "0x4680",
  "end": "0x9ce0",
  "commands": [
    {
      "op": 108,
      "op_name": null,
      "word": "0xf000006c",
      "source_offset": "0x4680",
      "scr_word_index": 0,
      "raw": ["0x00000000"],
      "text": []
    }
  ],
  "text": []
}
```

## Fields

- `scene`: caller-provided scene name.
- `source`: source overlay path.
- `overlay_base`: virtual address corresponding to file offset `0`; currently `0x4d3600`.
- `start`, `end`: file-offset range scanned.
- `commands`: opcode occurrences in file order.
  - `op`: opcode number (`word - 0xF0000000`).
  - `op_name`: reserved; currently `null`.
  - `word`: original opcode word.
  - `source_offset`: file offset of opcode word.
  - `scr_word_index`: index in `scr_adr` relative to `start`.
  - `raw`: non-opcode words until next opcode, preserved as hex strings.
  - `text`: text strings referenced by raw operand pointers that contain `\k` or `\p`.
- `text`: ordered de-duplicated dialogue/narration strings collected from commands.

## Current limitations

- Exact operand counts are not yet encoded; `raw` preserves everything.
- Pointer operands are not yet resolved into typed fields.
- Conditional targets, variables, choices, asset references, and audio references need typed mapping.
- Original PS2 padding inside strings may remain.
- Some text fragments can cross fixed slots; downstream renderers may need combining.
- `op_name` is reserved for `docs/opcode-map.md` mapping.

## Ren'Py rendering

`tools/render_renpy.py` currently reads `text`, strips `\k`, `\p`, removes `\k\p`, trims padding, splits `Speaker: "..."`, and emits a minimal label. It does not yet render PS2 backgrounds, characters, voice, effects, conditionals, or choices from commands. Unknown commands remain in JSON but are not emitted to Ren'Py.
