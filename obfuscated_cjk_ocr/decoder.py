"""End-to-end font decoder.

Given an obfuscated font and reference tables, walk every glyph in the
font, run the recognition cascade, and return a mapping from each
obfuscated codepoint to the real Unicode character its glyph draws.

The mapping can then be applied to any string from the obfuscated
codepoint space — e.g. the visible-but-gibberish text from a webpage —
to recover the real text.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ._glyph_extraction import iter_font_glyphs
from .ocr import Tables, recognize


def decode_font(
    obfuscated_font_path: str,
    tables: Tables,
    *,
    confusables_rules: list[dict] | None = None,
    variant_map: dict[str, str] | None = None,
    top_k: int = 40,
    min_codepoint: int = 0x80,
    max_glyphs: int | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> dict[int, str]:
    """Recognise every glyph in an obfuscated font, return a codepoint map.

    Args:
        obfuscated_font_path: Path to the obfuscated font binary.
        tables: Reference tables produced by :func:`build_reference_tables`.
        confusables_rules: Optional stage-3 correction ruleset (a list of
            dicts; see :mod:`confusables`). Improves accuracy on known
            visually-similar pairs.
        variant_map: Optional ``{char: char}`` post-processing table that
            collapses Unicode-distinct but visually-identical characters
            to a canonical form — e.g. ``{"両": "雨", "靣": "面"}``.
            Applied after the cascade and confusables. ``NFKD``
            normalisation already handles the CJK Compatibility
            Ideographs block; supply *variant_map* for other variant
            ranges (CJK Ext A, Kangxi Radicals, etc.).
        top_k: Number of stage-1 survivors fed to stage 2. Default 40.
        min_codepoint: Skip codepoints below this. Default ``0x80`` excludes
            ASCII (which obfuscated fonts almost never remap).
        max_glyphs: Cap the number of glyphs decoded. Useful for testing
            and partial decoding; ``None`` (default) decodes every glyph.
        progress_callback: If supplied, called as
            ``progress_callback(done, total)`` after each glyph. ``total``
            is the number of codepoints discovered up-front and is fixed
            across all calls in one invocation; ``done`` ranges from 1
            upward.

    Returns:
        A dict ``{obfuscated_codepoint: real_unicode_char}``. Use it as a
        translation table::

            mapping = decode_font("obf.woff2", tables)
            real_text = "".join(mapping.get(ord(c), c) for c in obfuscated_text)
    """
    if not Path(obfuscated_font_path).exists():
        raise FileNotFoundError(f"Font not found: {obfuscated_font_path}")

    # Two-pass approach so the callback can report a meaningful total:
    # pass 1 enumerates codepoints, pass 2 renders and recognises.
    from ._glyph_extraction import _open_ttfont
    all_cps = sorted(
        cp for cp in _open_ttfont(obfuscated_font_path).getBestCmap().keys()
        if cp >= min_codepoint
    )
    total = len(all_cps) if max_glyphs is None else min(max_glyphs, len(all_cps))

    mapping: dict[int, str] = {}
    done = 0
    for cp, bitmap in iter_font_glyphs(
        obfuscated_font_path,
        min_codepoint=min_codepoint,
        max_glyphs=max_glyphs,
    ):
        char, _dist, _top = recognize(
            bitmap,
            tables,
            top_k=top_k,
            confusables_rules=confusables_rules,
            variant_map=variant_map,
        )
        mapping[cp] = char
        done += 1
        if progress_callback is not None:
            progress_callback(done, total)
    return mapping
