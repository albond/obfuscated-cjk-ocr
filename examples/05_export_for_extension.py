"""Export Python-built reference tables to the compact binary format
consumed by the Chrome extension demo.

Run this once after building tables. The output ``.bin`` is what you
load in the extension's "Reference tables" file picker.

Usage:
    python examples/05_export_for_extension.py \\
        --tables ref_tables.npz \\
        --out ref_tables.bin
"""

from __future__ import annotations

import argparse
from pathlib import Path

from obfuscated_cjk_ocr import export_tables_for_js, load_tables


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables", required=True,
                        help="Input .npz (built with 02_build_tables.py)")
    parser.add_argument("--out", default="ref_tables.bin",
                        help="Output binary file")
    args = parser.parse_args()

    tables = load_tables(args.tables)
    export_tables_for_js(tables, args.out)

    size = Path(args.out).stat().st_size
    print(f"Exported {len(tables)} entries -> {args.out}  ({size / 1024 / 1024:.2f} MB)")


if __name__ == "__main__":
    main()
