"""Decode an obfuscated font end-to-end: produce a {codepoint: real_char}
mapping covering every glyph in the font.

Apply the mapping to any string from the obfuscated codepoint space to
recover the real text. This is the full pipeline step 3.

Usage:
    python examples/04_decode_font.py \\
        --obfuscated path/to/obfuscated.woff2 \\
        --tables ref_tables.npz \\
        --confusables confusables_example.json \\
        --out mapping.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from obfuscated_cjk_ocr import confusables, decode_font, load_tables


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obfuscated", required=True,
                        help=".otf/.ttf/.woff/.woff2 to decode")
    parser.add_argument("--tables", required=True,
                        help="Reference tables (built with 02_build_tables.py)")
    parser.add_argument("--confusables", default=None,
                        help="Optional confusables JSON ruleset")
    parser.add_argument("--variant-map", default=None,
                        help='Optional {"variant": "canonical"} JSON, e.g. '
                             'examples/variant_map_example.json')
    parser.add_argument("--out", default="mapping.json",
                        help="Where to write the JSON mapping")
    parser.add_argument("--top-k", type=int, default=40)
    parser.add_argument("--max-glyphs", type=int, default=None,
                        help="Cap the number of glyphs decoded (for quick experiments)")
    args = parser.parse_args()

    tables = load_tables(args.tables)
    rules = confusables.load_rules(args.confusables) if args.confusables else None
    variant_map = None
    if args.variant_map:
        with open(args.variant_map, encoding="utf-8") as fp:
            variant_map = json.load(fp)

    def _on_progress(done: int, total: int) -> None:
        if done == total or done % 25 == 0:
            print(f"  {done}/{total} glyphs decoded...", end="\r", flush=True)

    mapping = decode_font(
        args.obfuscated,
        tables,
        confusables_rules=rules,
        variant_map=variant_map,
        top_k=args.top_k,
        max_glyphs=args.max_glyphs,
        progress_callback=_on_progress,
    )

    # JSON keys must be strings → use "U+XXXX" form and the recovered char.
    serialisable = {
        f"U+{cp:04X}": char for cp, char in sorted(mapping.items())
    }
    Path(args.out).write_text(
        json.dumps(serialisable, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nDecoded {len(mapping)} glyphs -> {args.out}")
    print("\nExample (first 10 entries):")
    for cp, char in list(sorted(mapping.items()))[:10]:
        print(f"  U+{cp:04X}  →  {char}")


if __name__ == "__main__":
    main()
