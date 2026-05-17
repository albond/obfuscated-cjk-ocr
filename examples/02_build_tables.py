"""Build reference tables from a reference font.

Usage:
    python examples/02_build_tables.py \\
        --font fonts/NotoSansSC-Regular.otf \\
        --out ref_tables.npz
"""

from __future__ import annotations

import argparse

from obfuscated_cjk_ocr import build_reference_tables, save_tables


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", required=True, help="Reference font (.otf/.ttf)")
    parser.add_argument("--out", default="ref_tables.npz", help="Output archive")
    parser.add_argument("--coarse-gs", type=int, default=12)
    parser.add_argument("--fine-gs", type=int, default=16)
    parser.add_argument("--include-ext-a", action="store_true",
                        help="Also iterate CJK Extension A (U+3400..U+4DBF)")
    parser.add_argument("--max-chars", type=int, default=None,
                        help="Cap the number of characters (quick experiments)")
    args = parser.parse_args()

    tables = build_reference_tables(
        args.font,
        coarse_gs=args.coarse_gs,
        fine_gs=args.fine_gs,
        include_ext_a=args.include_ext_a,
        max_chars=args.max_chars,
        progress=True,
    )
    save_tables(tables, args.out)
    print(f"\nSaved {len(tables)} entries -> {args.out}")


if __name__ == "__main__":
    main()
