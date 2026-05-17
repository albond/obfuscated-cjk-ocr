# Chrome extension demo — decoder

A minimal Chrome extension that consumes reference tables built by the
Python pipeline and decodes obfuscated text inside its own popup.
**It does not read or modify any web page** — all input (tables, font,
text) is supplied by the user; output stays in the popup.

The extension is a thin template: paste obfuscated text in, get
recovered text out. No site-specific code, no scraping, no DOM walking.

## End-to-end flow

```
   Python                                      Chrome extension
                                                                
   build_reference_tables(font.otf)                              
        |                                                        
        v                                                        
   ref_tables.npz                                                
        |                                                        
   export_tables_for_js                                          
        |                                                        
        v                                                        
   ref_tables.bin   ────────────────────►   "Tables" file picker 
                                                                |
   obfuscated.woff2 ────────────────────►   "Font" file picker  |
                                                                v
   obfuscated source text ──────────►    textarea  →  Decode → mapping
```

## What the popup does

1. **Load tables**: parse a `.bin` (the format header carries the grid
   sizes — `coarse_gs`, `fine_gs` — so the same JS code works regardless
   of how you built them in Python).
2. **Load font**: read the user-supplied font file, register it as a
   private FontFace named `ObfuscatedSourceFont`.
3. **On Decode**: for each unique non-ASCII codepoint in the source text,
   render that codepoint with the registered font onto a canvas, run the
   cascade against the loaded tables, record the recognised character.
   Apply the resulting mapping to the source text, display:
   - the decoded text
   - a small table of `obfuscated → real` pairs (first 25)

## Install (developer mode)

1. Open `chrome://extensions/`
2. Toggle **Developer mode** in the top-right
3. Click **Load unpacked**
4. Select the `chrome_extension/` directory

## How to produce the inputs

```bash
# 1. Build reference tables from a known reference font (e.g. Noto Sans SC):
python examples/02_build_tables.py \
    --font path/to/NotoSansSC-Regular.otf \
    --out ref_tables.npz

# 2. Export them to the binary format the extension reads:
python examples/05_export_for_extension.py \
    --tables ref_tables.npz \
    --out ref_tables.bin

# 3. In the popup:
#    - "Tables (.bin)"  →  ref_tables.bin
#    - "Font"           →  the obfuscated font you obtained
#    - "Source text"    →  the gibberish text rendered by that font
#    - click Decode.
```

## Files

- [`manifest.json`](manifest.json) — MV3 manifest. `default_popup` only;
  no `host_permissions`, no content scripts, no background workers.
- [`popup.html`](popup.html) — UI markup and styling.
- [`popup.js`](popup.js) — wiring: file pickers, FontFace registration,
  decode button, mapping table.
- [`ocr.js`](ocr.js) — cascade primitives and the binary tables loader
  (`loadTablesFromBinary`, `renderGlyph`, `tightCrop`, `occupancyGrid`,
  `densityGrid`, `recognize`, `decodeText`).

## Notes and limits

- **Grid sizes** are read from the tables header; if you build with
  non-default sizes the extension still works.
- **Performance**: Hamming over ~30 000 references takes ~50–200 ms per
  unique glyph in unoptimised JS. For a paragraph with ~50 unique chars
  expect a few seconds. Performance can be improved by packing the
  occupancy grid into `Uint32Array` and using bit-parallel `popcnt`;
  left as an exercise.
- **Density quantisation**: the `.bin` format stores density values as
  `uint8` (1/256 precision) rather than the Python `float32`. Sub-percent
  accuracy impact in the synthetic benchmark; 4× smaller file.
- **No translation in the extension**: once you have decoded real text,
  paste it into any translation service of your choice.
