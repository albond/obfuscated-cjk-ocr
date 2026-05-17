"""Core OCR primitives.

Public surface (re-exported from the package root):
    Tables               — dataclass holding the reference feature arrays
    render_glyph         — rasterise one character to a tight-cropped bitmap
    occupancy_grid       — binary GxG downsample (ink / no ink)
    density_grid         — continuous GxG downsample (fraction of ink)
    recognize            — two-stage cascade, optional stage-3 correction

The cascade matches a query glyph against a :class:`Tables` instance by
Hamming distance on a coarse occupancy grid, then re-ranks the survivors
by L2 distance on a finer density grid.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont


# ----------------------------------------------------------------------------
# Tables (the reference feature set)
# ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Tables:
    """Reference feature tables produced by :func:`build_reference_tables`.

    Attributes:
        chars:     1-D array of Unicode characters, one per row.
        coarse_gs: side length of the binary occupancy grid (e.g. 12).
        fine_gs:   side length of the float density grid (e.g. 16).
        occ:       shape ``(N, coarse_gs**2)``, dtype ``uint8`` — flattened
                   binary occupancy grids.
        den:       shape ``(N, fine_gs**2)``, dtype ``float32`` — flattened
                   density grids in ``[0, 1]``.
    """
    chars: np.ndarray
    coarse_gs: int
    fine_gs: int
    occ: np.ndarray
    den: np.ndarray

    def __len__(self) -> int:
        return int(self.chars.shape[0])


# ----------------------------------------------------------------------------
# Rendering
# ----------------------------------------------------------------------------

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _load_font(font_path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (font_path, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(font_path, size)
    return _FONT_CACHE[key]


def render_glyph(font_path: str, char: str, font_size: int = 128) -> np.ndarray | None:
    """Render *char* from *font_path* to a tight-cropped grayscale bitmap in [0, 1].

    Returns ``None`` if the font has no inked glyph for the character. The
    returned array is 2-D, float32; its shape varies with the glyph but the
    bounding box is always the inked region exactly.
    """
    font = _load_font(font_path, font_size)
    canvas = font_size * 2
    img = Image.new("L", (canvas, canvas), color=0)
    draw = ImageDraw.Draw(img)

    bbox = draw.textbbox((0, 0), char, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if text_w <= 0 or text_h <= 0:
        return None

    tx = (canvas - text_w) // 2 - bbox[0]
    ty = (canvas - text_h) // 2 - bbox[1]
    draw.text((tx, ty), char, fill=255, font=font)

    arr = np.asarray(img, dtype=np.float32) / 255.0
    rows = arr.any(axis=1)
    cols = arr.any(axis=0)
    if not rows.any():
        return None

    rmin, rmax = np.where(rows)[0][[0, -1]]
    cmin, cmax = np.where(cols)[0][[0, -1]]
    return arr[rmin : rmax + 1, cmin : cmax + 1]


# ----------------------------------------------------------------------------
# Feature grids
# ----------------------------------------------------------------------------

def density_grid(bitmap: np.ndarray, gs: int = 16) -> np.ndarray:
    """Downsample *bitmap* to a ``gs x gs`` float32 grid (area-averaged)."""
    img = Image.fromarray((bitmap * 255).astype(np.uint8))
    resized = img.resize((gs, gs), Image.Resampling.BOX)
    return np.asarray(resized, dtype=np.float32) / 255.0


def occupancy_grid(bitmap: np.ndarray, gs: int, threshold: float = 0.5) -> np.ndarray:
    """Binarise the density grid at *threshold*. Returns ``uint8`` ``gs x gs``."""
    return (density_grid(bitmap, gs) >= threshold).astype(np.uint8)


# ----------------------------------------------------------------------------
# Recognition cascade
# ----------------------------------------------------------------------------

def recognize(
    query_bitmap: np.ndarray,
    tables: Tables,
    *,
    top_k: int = 40,
    confusables_rules: list[dict] | None = None,
    variant_map: dict[str, str] | None = None,
) -> tuple[str, float, list[str]]:
    """Two-stage cascade recognition with optional stage-3 correction and
    optional variant-canonical normalisation.

    Stage 1 (coarse occupancy filter):
        Compute the occupancy grid at ``tables.coarse_gs``, Hamming-rank
        against ``tables.occ``, keep the top *top_k* survivors.

    Stage 2 (density refinement):
        Among the survivors, compute the density grid at ``tables.fine_gs``
        and pick the candidate with the smallest L2 distance.

    Stage 3 (optional confusables correction):
        If *confusables_rules* is supplied, apply
        :func:`confusables.apply` to the stage-2 winner. May override the
        prediction for known visually-similar pairs (e.g. ``日`` vs ``曰``).

    Variant remap (optional, applied last):
        If *variant_map* is supplied, look up the (post-confusables) result
        in it and substitute the value if present. Useful for collapsing
        visually-identical but Unicode-distinct codepoints to a canonical
        form — e.g. ``両`` → ``雨``, ``靣`` → ``面``. ``NFKD`` already
        covers the CJK Compatibility Ideographs block (U+F900..U+FAFF);
        this hook is for variants outside that block (CJK Ext A, Kangxi
        Radicals, etc.) where shape and meaning diverge but the closest
        glyph in the reference font is the wrong codepoint.

    Returns ``(best_char, best_distance, top_k_chars_sorted)``. When a
    correction or variant remap fires, ``best_char`` reflects the final
    answer; ``best_distance`` and ``top_k_chars_sorted`` still reflect
    the raw cascade.
    """
    q_occ = occupancy_grid(query_bitmap, tables.coarse_gs).reshape(-1)
    q_den = density_grid(query_bitmap, tables.fine_gs).reshape(-1)

    hamming_dists = np.count_nonzero(tables.occ != q_occ, axis=1)
    k = min(top_k, len(hamming_dists))
    survivor_idx = np.argpartition(hamming_dists, k - 1)[:k]

    survivor_den = tables.den[survivor_idx]
    l2_dists = np.linalg.norm(survivor_den - q_den, axis=1)
    order = np.argsort(l2_dists)

    sorted_survivors = survivor_idx[order]
    best_idx = sorted_survivors[0]
    best_dist = float(l2_dists[order[0]])
    top_k_chars = [str(tables.chars[i]) for i in sorted_survivors]
    best_char = str(tables.chars[best_idx])

    if confusables_rules:
        from . import confusables as _confusables
        best_char = _confusables.apply(best_char, query_bitmap, confusables_rules)

    if variant_map:
        best_char = variant_map.get(best_char, best_char)

    return best_char, best_dist, top_k_chars
