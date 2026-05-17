"""Recognise a single character rendered from a font against a reference table.

Usage:
    python examples/03_recognize_glyph.py \\
        --tables ref_tables.npz \\
        --font fonts/NotoSansSC-Regular.otf \\
        --char 中
"""

from __future__ import annotations

import argparse

from obfuscated_cjk_ocr import confusables, load_tables, recognize, render_glyph


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables", required=True, help="Path to ref_tables.npz")
    parser.add_argument("--font", required=True,
                        help="Font used to render the query glyph")
    parser.add_argument("--char", default="中", help="Character to recognise")
    parser.add_argument("--top-k", type=int, default=40)
    parser.add_argument("--confusables", default=None,
                        help="Path to a confusables JSON ruleset (optional)")
    parser.add_argument("--variant-map", default=None,
                        help='Path to a {"variant": "canonical"} JSON (optional)')
    args = parser.parse_args()

    tables = load_tables(args.tables)
    bitmap = render_glyph(args.font, args.char)
    if bitmap is None:
        raise SystemExit(f"Font has no glyph for '{args.char}'")

    rules = confusables.load_rules(args.confusables) if args.confusables else None
    variant_map = None
    if args.variant_map:
        import json
        with open(args.variant_map, encoding="utf-8") as fp:
            variant_map = json.load(fp)
    best, dist, top_k = recognize(
        bitmap, tables,
        top_k=args.top_k,
        confusables_rules=rules,
        variant_map=variant_map,
    )
    correct = "OK" if best == args.char else "MISS"
    print(f"Query glyph         : {args.char}")
    print(f"Best match          : {best}   [{correct}]")
    print(f"L2 distance         : {dist:.4f}")
    print(f"Top 5 candidates    : {' '.join(top_k[:5])}")


if __name__ == "__main__":
    main()
