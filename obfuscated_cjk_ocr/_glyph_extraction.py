"""Read a font binary, enumerate its glyphs, render each to a bitmap.

Internal module. Supports ``.otf``, ``.ttf``, ``.woff``, ``.woff2`` (the
last one requires the ``brotli`` package, which the package declares as a
dependency).

WOFF / WOFF2 files are converted to a transient ``.ttf`` cached in the
system temp directory so that PIL (which only accepts TTF/OTF for
``ImageFont.truetype``) can render them.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Callable, Iterator

import numpy as np
from fontTools.ttLib import TTFont

from .ocr import render_glyph


def _open_ttfont(font_path: str, font_number: int = 0) -> TTFont:
    """Open a font with fontTools, picking the first face if the file is a
    TrueType Collection (.ttc / .otc).

    fontTools refuses to open TTC files without an explicit ``fontNumber``;
    most callers want the first face (PIL's own default for TTC), so 0 is
    used by default.
    """
    suffix = Path(font_path).suffix.lower()
    if suffix in {".ttc", ".otc"}:
        return TTFont(font_path, fontNumber=font_number)
    return TTFont(font_path)


def font_codepoints(font_path: str, *, font_number: int = 0) -> set[int]:
    """Return the set of Unicode codepoints the font defines glyphs for."""
    return set(_open_ttfont(font_path, font_number).getBestCmap().keys())


def _ensure_renderable(font_path: str) -> str:
    """Return a path PIL can pass to ``ImageFont.truetype``.

    For ``.ttf`` / ``.otf`` / ``.ttc`` / ``.otc`` the path is returned
    unchanged (PIL handles TTC collections via the default ``index=0``).
    For ``.woff`` / ``.woff2`` the wrapper is stripped via fontTools and
    a ``.ttf`` is cached in the system temp directory.
    """
    p = Path(font_path)
    suffix = p.suffix.lower()
    if suffix in {".ttf", ".otf", ".ttc", ".otc"}:
        return str(p)

    cache = Path(tempfile.gettempdir()) / f"_ocfo_{p.stem}.ttf"
    if cache.exists():
        return str(cache)

    font = _open_ttfont(font_path)
    font.flavor = None
    font.save(str(cache))
    return str(cache)


def iter_font_glyphs(
    font_path: str,
    *,
    min_codepoint: int = 0x80,
    codepoint_filter: Callable[[int], bool] | None = None,
    max_glyphs: int | None = None,
    font_size: int = 128,
    font_number: int = 0,
) -> Iterator[tuple[int, np.ndarray]]:
    """Iterate ``(codepoint, bitmap)`` for every renderable glyph in the font.

    Args:
        font_path: ``.otf`` / ``.ttf`` / ``.woff`` / ``.woff2`` file.
        min_codepoint: Skip codepoints below this value. The default ``0x80``
            excludes ASCII (which obfuscated fonts almost never remap).
        codepoint_filter: Optional predicate; only codepoints for which it
            returns ``True`` are yielded. Applied after *min_codepoint*.
        max_glyphs: Cap the number of yielded glyphs. Useful when the caller
            only needs a representative sample (e.g. for font identification).
        font_size: Render size passed to :func:`render_glyph`.

    Yields:
        Pairs of ``(codepoint, bitmap)`` where *bitmap* is a tight-cropped
        grayscale ndarray in ``[0, 1]``. Codepoints with no inked glyph are
        silently skipped.
    """
    renderable = _ensure_renderable(font_path)
    cps = sorted(_open_ttfont(font_path, font_number).getBestCmap().keys())
    yielded = 0
    for cp in cps:
        if cp < min_codepoint:
            continue
        if codepoint_filter is not None and not codepoint_filter(cp):
            continue
        bitmap = render_glyph(renderable, chr(cp), font_size=font_size)
        if bitmap is None:
            continue
        yield cp, bitmap
        yielded += 1
        if max_glyphs is not None and yielded >= max_glyphs:
            return
