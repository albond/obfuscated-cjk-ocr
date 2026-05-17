# Engineering notes

Things you only discover by implementing this. Organised by where they
hurt: font handling, rendering, recognition, surrounding system.

---

## Font handling

### The `glyph.unicode` trap for CID-keyed fonts

Many CJK fonts (Noto Sans SC, Source Han Sans, Adobe-Identity-0 family
in general) are **CID-keyed**: glyphs are addressed by an internal
Character ID, not directly by Unicode codepoint. The mapping
`Unicode → CID → glyph` lives in a `cmap` table.

If you build your reference set by walking all glyphs and reading
`glyph.unicode` from each (which is what naïve opentype.js / fontTools
code does), you get the *CID* — an integer in the font's private
numbering scheme — not the Unicode codepoint. The result is silent,
catastrophic, and looks like ~3% accuracy loss spread across "random"
characters: any character whose CID and codepoint happen to coincide
works; anything else is mis-labelled in your reference database.

Symptoms when this is going wrong:
- A handful of specific common characters consistently misrecognised
  (`一`, `面`, `雨`, `自`, `风`, `口` — anything with a low CID).
- Accuracy on synthetic test is great if you build the test set the
  same way, terrible if you build it from real text.

The fix is to iterate Unicode codepoints, not glyph indices, and use
the font's `charToGlyph` / cmap lookup:

```python
for cp in range(0x4E00, 0xA000):
    glyph = font.getBestCmap().get(cp)
    if glyph is None:
        continue
    # Render or process glyph...
```

The JS equivalent (opentype.js):

```javascript
const glyph = font.charToGlyph(String.fromCodePoint(cp));
if (!glyph || glyph.index === 0) continue; // .notdef
```

This is the single most common reason a well-implemented cascade fails
to reach published accuracy numbers. Always do this round-trip even on
non-CID fonts; it's a no-op there and a save in the CID case.

### CJK ranges to cover

For a complete reference, you typically want:
- `U+4E00..U+9FFF` — CJK Unified Ideographs (the bulk, ~20 000 chars)
- `U+3400..U+4DBF` — CJK Extension A (~6 500 chars)
- `U+F900..U+FAFF` — CJK Compatibility Ideographs (small, ~500 chars,
  mostly Korean-Hanja duplicates)

Higher extensions (B through G) contain rare characters; most real
content lives in Unified + Ext A. Compatibility Ideographs are
*shape-duplicates* of characters in Unified — when matched, the most
useful thing is to normalise them to their Unified canonical form via
`unicodedata.normalize('NFKD', ...)`.

### Recognising an "obfuscated" font on a multi-font page

Pages often load several fonts: system fonts for UI, brand fonts for
headings, and the obfuscated font for content. Heuristics that work:

- **Glyph count.** Real CJK fonts have 20 000+ glyphs. Obfuscated fonts
  are typically much smaller — 100 to 2 500 glyphs — because they only
  remap characters that actually appear in the page or chapter.
  `font.numGlyphs > 5000 → skip` filters out most legitimate CJK fonts.
- **Family name blacklist.** Names like `PingFang`, `Source Han Sans`,
  `Microsoft YaHei`, `SimHei`, `Noto Sans`, generic `serif` /
  `sans-serif` / `system-ui` — these are never the obfuscated font.
- **Family name shape.** Obfuscated fonts often have machine-generated
  names: `QKDVJSPK`, `JQRQNRVQ` — 6–10 uppercase letters with no
  meaning. This is a soft signal but useful for triage.
- **Font binary size.** A real CJK font is multi-megabyte (Noto Sans SC
  is ~16 MB). An obfuscated font for one chapter is typically 50–500 KB.

Combine these into a confidence score, sort candidates, and try the
most likely first. Bail if no candidate produces a sane mapping.

### Multiple obfuscated fonts on one page

Some sources use two obfuscated fonts simultaneously: one for the
common-character range and a second for an extended range or a per-page
variant. Decode them independently; the codepoint spaces won't overlap
if the obfuscation is designed properly, so a unified `cp → real_char`
dictionary works fine.

---

## Rendering

### Pixel-aligning the bounding box

Tight-cropping to non-zero pixels is essential, but be aware:
- Anti-aliasing can leave a single-pixel halo of `value=1..10/255`
  around the actual glyph. If you crop at "non-zero", your bbox
  includes that halo and your features include faint smudges around
  the perimeter. Either threshold first (`bitmap > 0.05`) or render at
  a high enough resolution that the halo is one cell at most.
- Some characters render with extremely thin strokes that don't trip
  the threshold at small font sizes. Render at ≥ 96 px font size; at
  64 px you start losing thin strokes in Noto Sans SC.

### Matching reference and query rendering

You want the reference and query renderings to differ as little as
possible. That means:
- Same font size (within a factor of 2; the area-average downsampling
  smooths small differences).
- Same anti-aliasing mode if possible. In practice this rarely matters
  for the cascade — the area-average kills most of the AA noise — but
  it does affect confusables-stage features.
- For browser-extracted glyphs: render through the same canvas
  pipeline (2D context, `fillText`). Don't use SVG-to-canvas conversion
  unless you have to; it introduces sub-pixel offsets that subtly shift
  features.

### Empty glyph detection

Some "glyphs" you'll iterate over are empty (`.notdef`, spaces, control
characters, or characters not present in the font). Defensive crop:
```python
rows = bitmap.any(axis=1)
if not rows.any():
    return None  # skip
```
Failing to handle this gives downstream code zeros that propagate as
spurious matches.

---

## Recognition

### Computing distances in bulk

The naïve `for ref in references: distance(query, ref)` loop is ~10×
slower than the vectorised equivalent. Pre-stack references into a
single `(N, GS*GS)` NumPy array at build time, then:

```python
# Hamming on packed bits
xor = np.bitwise_xor(refs_packed, query_packed_broadcast)
# popcount via lookup
distances = popcount_table[xor].sum(axis=1)

# Or, on unpacked uint8 grids:
distances = np.count_nonzero(refs_grids != query_grid, axis=1)

# Or, density L2:
distances = np.linalg.norm(refs_dens - query_den, axis=1)
```

Pre-stacking is also a memory win: a 30 000 × 144-bit Hamming array
fits in ~540 KB packed.

### Pre-computing fill ratios

A useful pre-filter, especially when N is very large: each reference
glyph has a *fill ratio* (fraction of cells with ink). A query with
fill ratio `f_q` cannot Hamming-match any reference with fill ratio
`f_r` if `|f_q − f_r| × cells > best_distance`. This lets you skip
large chunks of the reference set without computing any Hamming.

Pre-compute `fill_ratios = ref_grids.mean(axis=1)` once at build time;
use it to gate the inner loop at query time. Speedup: 2–5× depending
on character set diversity.

### Cascade resolutions: don't mix sub-pixel rendering with grid

If your renderer uses LCD sub-pixel anti-aliasing (Cleartype, Core
Graphics on macOS pre-Mojave), `bitmap[r, c]` can be biased red or
blue depending on column position. For grayscale features this looks
like noise. Either disable sub-pixel AA at render time, or convert
RGB → luminance before computing grids.

### Confusables discovery workflow

Don't try to enumerate confusable pairs by hand. The repeatable process:

1. Run `benchmark.py` on a few thousand random characters with stage 1
   + stage 2 only.
2. Look at the most frequent `(truth, predicted)` confusion counts.
3. For each pair with count ≥ 3, render both characters side by side
   at multiple resolutions and visually identify a region of the glyph
   where they differ.
4. Add a rule to `confusables.json` with that region and a threshold.
5. Re-run benchmark; the pair should disappear from the top-confusions
   list.

Most pairs are stable across fonts within a family (sans vs sans).
Pairs that flip across families (e.g. a serif version distinguishes
them but a sans does not) are a sign that your reference font doesn't
match your obfuscated font's style closely enough.

---

## Surrounding system

These are the problems you hit when you wrap recognition in something
useful. They're general, not specific to any particular source, but
they're where most engineering time goes.

### Rendering-aware text extraction patterns

If the text you're reading is constructed in any way other than a
plain `<p>some text</p>`, naive `element.textContent` will give you
the wrong string. Patterns to watch for (all of these exist in
various commercial deployments):

- **Real character in CSS pseudo-element.** The DOM says `<span>X</span>`
  where X is decoy; the actual character is in `::before { content: "中"
  }` and is what the user sees. You must consult
  `getComputedStyle(el, "::before").content` and use that value
  instead.
- **Decoy children.** Inside a span, there are several `<samp>` or
  similar tags; only one is rendered (the others have `display:none`
  or zero width). Filter by `getBoundingClientRect()` width or
  computed visibility before reading text.
- **Scrambled reading order.** Multiple paragraphs in the DOM,
  reordered visually with CSS `order:` or absolute positioning. The
  DOM order is wrong; visual order is right. Sort all visible text
  fragments by `(row_y, x)` (rounded `y` first, then `x`) before
  joining.
- **Whitespace-only invisible decoys.** Elements with non-trivial text
  but rendered width near zero. `rect.width < 0.5` is a safe filter.

In all these cases, the principle is: **trust what is rendered, not
what is in the source.** The only reliable signal for "what does the
user actually see at position (x, y)" is the layout engine's own
output.

### Splitting work between offline and online

Reference table building is heavy (~60 s for ~30 000 glyphs). Don't do
it in the hot path. Build offline, serialise, ship the resulting blob.

For browser deployments, the cascade itself is fast enough to run on
the page, but loading a 8 MB occupancy + 4 MB density blob from disk
isn't free. Strategies:
- Cache the blob in `IndexedDB` after first download, version it so
  you can invalidate when the reference is rebuilt.
- For per-page obfuscated fonts, only decode the codepoints that
  actually appear in the page text — typically a few hundred unique
  glyphs out of the thousands in the obfuscated font. The full
  reference set is needed (as the search space) but the per-page
  decoding work is small.

### Memory budget

A reasonable target:
- Occupancy at 12×12, packed: 30 000 × 18 bytes ≈ **540 KB**
- Density at 16×16, float32: 30 000 × 1024 bytes ≈ **30 MB**

The density grid dominates. If 30 MB is too much (mobile, embedded),
quantise to uint8 (4× saving with negligible accuracy cost) or
store fewer references.

### When recognition is wrong

The cascade is deterministic: same input, same output. When it's wrong
on a real glyph, it will be wrong every time. So:
- Make it possible to inspect the top-K alternatives and the distances,
  not just the top-1.
- Log query bitmaps for any query where `distance(top1) − distance(top2)
  < epsilon` — these are the cases where a small render difference
  could flip the answer. They're your training data for the next
  iteration of confusables rules.
- Keep the reference build deterministic and reproducible, so an error
  found today against tomorrow's reference is comparable.

### Adding new scripts

If you want to extend this to a script the cascade was not designed
for (any non-CJK obfuscated font):
- Re-tune `coarse_GS` to the script's complexity. Simpler scripts can
  use 8×8; more intricate scripts may want 16×16.
- Density grid resolution can stay at 16×16; it's already script-
  agnostic.
- Build a fresh confusables table from scratch. Each script has its
  own visually-similar pairs (CJK has `日`/`曰`, `万`/`方`; Latin has
  lowercase/uppercase lookalikes; other scripts have their own); old
  rules don't transfer.
- Verify that your rendering pipeline handles the script's combining
  marks correctly (diacritics, vowel signs). If they render in a
  separate cluster, you may need to crop bbox per-base-glyph rather
  than per-cluster.
