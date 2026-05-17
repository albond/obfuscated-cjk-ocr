"""OCR for CJK characters from obfuscated web fonts.

Public API (the three usual steps):

    find_closest_font(obfuscated_font_path, candidate_font_paths)
        Given an obfuscated font binary and a list of candidate reference
        fonts, return the candidate that visually matches best.

    build_reference_tables(reference_font_path)
        Render every CJK glyph from a reference font, compute occupancy +
        density features, return a Tables object ready for recognition.

    decode_font(obfuscated_font_path, tables)
        For each glyph in the obfuscated font, recognise it against the
        tables and return a dict mapping the obfuscated codepoint to the
        real Unicode character.

Lower-level building blocks (useful for custom pipelines):

    recognize(query_bitmap, tables, ...)
    render_glyph(font_path, char, font_size=128)
    occupancy_grid(bitmap, gs)
    density_grid(bitmap, gs)

Persistence:

    save_tables(tables, path)
    load_tables(path) -> Tables

Confusables (optional stage-3 correction):

    confusables.apply, confusables.load_rules, confusables.REGIONS
"""

from __future__ import annotations

from . import confusables
from .build_tables import (
    build_reference_tables,
    export_tables_for_js,
    load_tables,
    save_tables,
)
from .decoder import decode_font
from .identification import find_closest_font
from .ocr import (
    Tables,
    density_grid,
    occupancy_grid,
    recognize,
    render_glyph,
)

__all__ = [
    "Tables",
    "build_reference_tables",
    "decode_font",
    "density_grid",
    "export_tables_for_js",
    "find_closest_font",
    "load_tables",
    "occupancy_grid",
    "recognize",
    "render_glyph",
    "save_tables",
    "confusables",
]

__version__ = "0.1.0"
