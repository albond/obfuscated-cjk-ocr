/**
 * Cascade recogniser, browser side.
 *
 * Pipeline mirrors `obfuscated_cjk_ocr/ocr.py`:
 *   1. Render a glyph onto a canvas with the supplied font family.
 *   2. Tight-crop to the inked bounding box.
 *   3. Coarse occupancy grid (binary) — fast Hamming filter.
 *   4. Fine density grid (continuous) — L2 re-ranking.
 *
 * Reference tables are loaded from a binary blob exported by the Python
 * function `obfuscated_cjk_ocr.export_tables_for_js`. The format header
 * carries the coarse / fine grid sizes; everything downstream reads them
 * from the loaded tables rather than relying on hard-coded constants.
 *
 * Operates on ImageData from a canvas; does not touch the host page.
 */

const OCC_THRESHOLD = 0.5;

/** Render `char` to a canvas using the given font-family, return the ImageData. */
function renderGlyph(char, fontFamily, renderSize = 96) {
  const canvas = document.createElement("canvas");
  canvas.width = renderSize;
  canvas.height = renderSize;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "black";
  ctx.fillRect(0, 0, renderSize, renderSize);
  ctx.fillStyle = "white";
  ctx.font = `${Math.floor(renderSize * 0.78)}px "${fontFamily}"`;
  ctx.textBaseline = "middle";
  ctx.textAlign = "center";
  ctx.fillText(char, renderSize / 2, renderSize / 2);
  return ctx.getImageData(0, 0, renderSize, renderSize);
}

/** Find the tightest bounding box of inked pixels. */
function tightCrop(img) {
  const { width: w, height: h, data } = img;
  let minX = w, minY = h, maxX = -1, maxY = -1;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (data[(y * w + x) * 4] > 0) {
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  if (maxX < 0) return null;
  return { minX, minY, maxX, maxY };
}

/** Area-averaged downsample to a GxG float density grid in [0, 1]. */
function densityGrid(img, bbox, GS) {
  const { minX, minY, maxX, maxY } = bbox;
  const stride = img.width;
  const data = img.data;
  const w = maxX - minX + 1;
  const h = maxY - minY + 1;
  const out = new Float32Array(GS * GS);

  for (let r = 0; r < GS; r++) {
    const y0 = minY + Math.floor((r * h) / GS);
    const y1 = Math.max(minY + Math.floor(((r + 1) * h) / GS), y0 + 1);
    for (let c = 0; c < GS; c++) {
      const x0 = minX + Math.floor((c * w) / GS);
      const x1 = Math.max(minX + Math.floor(((c + 1) * w) / GS), x0 + 1);
      let sum = 0;
      let cnt = 0;
      for (let y = y0; y < y1; y++) {
        for (let x = x0; x < x1; x++) {
          sum += data[(y * stride + x) * 4];
          cnt++;
        }
      }
      out[r * GS + c] = cnt > 0 ? sum / (cnt * 255) : 0;
    }
  }
  return out;
}

/** Binary occupancy grid: 1 where density >= OCC_THRESHOLD. */
function occupancyGrid(img, bbox, GS) {
  const den = densityGrid(img, bbox, GS);
  const out = new Uint8Array(GS * GS);
  for (let i = 0; i < den.length; i++) out[i] = den[i] >= OCC_THRESHOLD ? 1 : 0;
  return out;
}

/** Hamming distance between two equal-length binary grids. */
function hamming(a, b) {
  let d = 0;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) d++;
  return d;
}

/** L2 distance between two equal-length float arrays. */
function l2(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i++) {
    const d = a[i] - b[i];
    s += d * d;
  }
  return Math.sqrt(s);
}

/**
 * Parse a reference-table binary produced by
 * `obfuscated_cjk_ocr.export_tables_for_js`. Layout (little-endian):
 *
 *   offset  size  field
 *   0       4     magic 'OCFO'
 *   4       1     version (1)
 *   5       1     coarse_gs
 *   6       1     fine_gs
 *   7       4     count (uint32)
 *   11      ...   `count` records, each:
 *                   4 B  codepoint (uint32)
 *                   B B  packed occupancy bits, B = ceil(coarse_gs²/8)
 *                   C B  density grid, C = fine_gs² bytes (uint8 → /255)
 *
 * Returns an object compatible with `recognize`:
 *   { refs: Array<{ char, occ, den }>, coarseGS, fineGS }
 */
function loadTablesFromBinary(arrayBuffer) {
  const view = new DataView(arrayBuffer);

  const magic = String.fromCharCode(
    view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3)
  );
  if (magic !== "OCFO") {
    throw new Error("Bad magic bytes: not an OCFO tables file");
  }
  const version = view.getUint8(4);
  if (version !== 1) {
    throw new Error(`Unsupported OCFO version: ${version}`);
  }
  const coarseGS = view.getUint8(5);
  const fineGS = view.getUint8(6);
  const count = view.getUint32(7, true);

  const occBits = coarseGS * coarseGS;
  const occBytes = Math.ceil(occBits / 8);
  const denBytes = fineGS * fineGS;

  const refs = [];
  let off = 11;
  for (let i = 0; i < count; i++) {
    const cp = view.getUint32(off, true);
    off += 4;

    const occ = new Uint8Array(occBits);
    for (let b = 0; b < occBits; b++) {
      const byteIdx = off + (b >> 3);
      const bitIdx = b & 7;
      occ[b] = (view.getUint8(byteIdx) >> bitIdx) & 1;
    }
    off += occBytes;

    const den = new Float32Array(denBytes);
    for (let j = 0; j < denBytes; j++) {
      den[j] = view.getUint8(off + j) / 255;
    }
    off += denBytes;

    refs.push({ char: String.fromCodePoint(cp), occ, den });
  }

  return { refs, coarseGS, fineGS };
}

/**
 * Two-stage cascade against `tables`. Returns sorted top-K candidates
 * `[{ char, dist }, ...]` ordered by ascending L2 distance.
 */
function recognize(queryImg, tables, topK = 40) {
  const bbox = tightCrop(queryImg);
  if (!bbox) return [];
  const qOcc = occupancyGrid(queryImg, bbox, tables.coarseGS);
  const qDen = densityGrid(queryImg, bbox, tables.fineGS);

  const scored = tables.refs.map((ref) => ({ ref, h: hamming(qOcc, ref.occ) }));
  scored.sort((a, b) => a.h - b.h);
  const survivors = scored.slice(0, topK);

  return survivors
    .map(({ ref }) => ({ char: ref.char, dist: l2(qDen, ref.den) }))
    .sort((a, b) => a.dist - b.dist);
}

/**
 * Decode a string by replacing each non-ASCII codepoint with its
 * recognised real character. Renders each unique non-ASCII char once
 * using `fontFamily`, runs `recognize`, caches the result.
 *
 * Returns `{ decoded, mapping }`. `mapping` is an object keyed by the
 * obfuscated character, value is the recognised real character.
 */
function decodeText(sourceText, tables, fontFamily) {
  const unique = [...new Set([...sourceText])].filter(
    (c) => c.codePointAt(0) > 0x7f
  );
  const mapping = {};
  for (const ch of unique) {
    const img = renderGlyph(ch, fontFamily);
    const ranked = recognize(img, tables, 40);
    if (ranked.length > 0) {
      mapping[ch] = ranked[0].char;
    }
  }
  const decoded = [...sourceText].map((c) => mapping[c] ?? c).join("");
  return { decoded, mapping };
}
