"""Identify which of several candidate reference fonts an obfuscated font
visually matches.

The strategy is **unlabeled voting**: no knowledge of what each obfuscated
glyph represents is needed. For each sampled glyph of the obfuscated font,
the routine finds its nearest-neighbour glyph in each candidate font (by
density-grid L2 distance). The candidate whose nearest-neighbour distances
sum to the smallest total is the winner.

This works because if the obfuscated font is a shape-identical remapping
of a candidate, *every* obfuscated glyph has an exact (or near-exact)
shape match in that candidate — so the minimum distance is near zero.
For a non-matching candidate the minimum distance for each obfuscated
glyph is larger.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ._glyph_extraction import iter_font_glyphs
from .ocr import density_grid


def _is_cjk(cp: int) -> bool:
    return (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF)


def _font_density_set(
    font_path: str,
    *,
    fine_gs: int,
    max_glyphs: int,
    cjk_only: bool,
) -> np.ndarray:
    """Render up to *max_glyphs* glyphs from *font_path*, return a stacked
    density-grid array of shape ``(N, fine_gs**2)``."""
    grids: list[np.ndarray] = []
    cp_filter = _is_cjk if cjk_only else None
    for _cp, bitmap in iter_font_glyphs(
        font_path,
        codepoint_filter=cp_filter,
        max_glyphs=max_glyphs,
    ):
        grids.append(density_grid(bitmap, fine_gs).reshape(-1))
    if not grids:
        return np.empty((0, fine_gs * fine_gs), dtype=np.float32)
    return np.stack(grids).astype(np.float32)


def find_closest_font(
    obfuscated_font_path: str,
    candidate_font_paths: list[str],
    *,
    sample_glyphs: int = 30,
    candidate_glyphs: int = 800,
    fine_gs: int = 16,
) -> tuple[str | None, dict[str, float]]:
    """Identify which of *candidate_font_paths* visually matches *obfuscated_font_path*.

    Args:
        obfuscated_font_path: Path to the obfuscated font binary
            (``.otf`` / ``.ttf`` / ``.woff`` / ``.woff2``).
        candidate_font_paths: Reference fonts to test against.
        sample_glyphs: How many glyphs to draw from the obfuscated font for
            the comparison. 30 is usually enough; raise for stricter
            discrimination, lower for speed.
        candidate_glyphs: How many CJK glyphs to load from each candidate
            for nearest-neighbour search. Higher = more accurate, slower.
        fine_gs: Density-grid resolution.

    Returns:
        ``(best_path, scores)`` where ``best_path`` is the winning candidate
        (or ``None`` if no candidate yielded any glyphs) and ``scores``
        maps each candidate path to its mean nearest-neighbour distance
        across the obfuscated sample.
    """
    if not Path(obfuscated_font_path).exists():
        raise FileNotFoundError(f"Obfuscated font not found: {obfuscated_font_path}")

    obf_grids = _font_density_set(
        obfuscated_font_path,
        fine_gs=fine_gs,
        max_glyphs=sample_glyphs,
        cjk_only=False,  # obfuscated codepoints can be anywhere
    )
    if obf_grids.size == 0:
        raise ValueError(f"No renderable glyphs found in {obfuscated_font_path}")

    scores: dict[str, float] = {}
    for cand_path in candidate_font_paths:
        if not Path(cand_path).exists():
            continue
        cand_grids = _font_density_set(
            cand_path,
            fine_gs=fine_gs,
            max_glyphs=candidate_glyphs,
            cjk_only=True,
        )
        if cand_grids.size == 0:
            continue

        # For each obfuscated grid, find nearest-neighbour distance in cand_grids.
        # Vectorise: dists[i, j] = ||obf[i] - cand[j]||  →  min over j.
        total = 0.0
        for obf in obf_grids:
            diffs = cand_grids - obf
            d = np.linalg.norm(diffs, axis=1)
            total += float(d.min())
        scores[cand_path] = total / len(obf_grids)

    if not scores:
        return None, {}
    best = min(scores, key=scores.get)
    return best, scores
