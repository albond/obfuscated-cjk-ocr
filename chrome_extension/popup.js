/**
 * Popup wiring for the decoder.
 *
 * Three inputs:
 *   - reference tables (.bin produced by `examples/05_export_for_extension.py`)
 *   - obfuscated font (.otf / .ttf / .woff / .woff2)
 *   - source text containing obfuscated codepoints
 *
 * On Decode:
 *   - register the font as a private FontFace family
 *   - for each unique non-ASCII codepoint in the source: render → cascade → record
 *   - apply the resulting mapping, display decoded text and the {obf → real} table
 *
 * Runs entirely inside this popup; no host-page access.
 */

const FONT_FAMILY = "ObfuscatedSourceFont";

let loadedTables = null;
let loadedFontFace = null;
let loadedFontUrl = null;

const $ = (id) => document.getElementById(id);

function setStatus(el, text, level) {
  el.textContent = text;
  el.classList.remove("ok", "err");
  if (level === "ok") el.classList.add("ok");
  if (level === "err") el.classList.add("err");
}

function updateDecodeBtn() {
  $("decodeBtn").disabled = !(loadedTables && loadedFontFace);
}

$("tablesFile").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    setStatus($("tablesStatus"), "loading…");
    const buf = await file.arrayBuffer();
    loadedTables = loadTablesFromBinary(buf);
    setStatus(
      $("tablesStatus"),
      `${loadedTables.refs.length} entries · ${loadedTables.coarseGS}×${loadedTables.coarseGS} / ${loadedTables.fineGS}×${loadedTables.fineGS}`,
      "ok"
    );
  } catch (err) {
    loadedTables = null;
    setStatus($("tablesStatus"), "load failed", "err");
    console.error(err);
  }
  updateDecodeBtn();
});

$("fontFile").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    setStatus($("fontStatus"), "loading…");
    if (loadedFontFace) {
      document.fonts.delete(loadedFontFace);
      if (loadedFontUrl) URL.revokeObjectURL(loadedFontUrl);
    }
    loadedFontUrl = URL.createObjectURL(file);
    loadedFontFace = new FontFace(FONT_FAMILY, `url(${loadedFontUrl})`);
    await loadedFontFace.load();
    document.fonts.add(loadedFontFace);
    setStatus($("fontStatus"), file.name, "ok");
  } catch (err) {
    loadedFontFace = null;
    setStatus($("fontStatus"), "load failed", "err");
    console.error(err);
  }
  updateDecodeBtn();
});

$("decodeBtn").addEventListener("click", () => {
  const source = $("sourceText").value;
  if (!source) return;

  const t0 = performance.now();
  const { decoded, mapping } = decodeText(source, loadedTables, FONT_FAMILY);
  const elapsed = performance.now() - t0;

  $("decodedText").textContent = decoded;

  const entries = Object.entries(mapping);
  $("mappingHeader").textContent =
    `Mapping (${entries.length} unique chars · ${elapsed.toFixed(0)} ms)`;

  const table = $("mappingTable");
  table.innerHTML =
    "<tr><th>codepoint</th><th>obf</th><th></th><th>real</th></tr>";
  for (const [src, dst] of entries.slice(0, 25)) {
    const cp = src.codePointAt(0).toString(16).toUpperCase().padStart(4, "0");
    const tr = document.createElement("tr");
    tr.innerHTML =
      `<td>U+${cp}</td>` +
      `<td class="glyph">${src}</td>` +
      `<td>→</td>` +
      `<td class="glyph">${dst}</td>`;
    table.appendChild(tr);
  }

  $("outputArea").hidden = false;
});
