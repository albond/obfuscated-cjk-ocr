"""Synthetic accuracy benchmark for the cascade recogniser.

Builds reference tables from one font, renders query glyphs from another
(typically the same one — accuracy is high when query == reference, and
drops gradually as the fonts diverge), and reports stage-1, stage-2, and
optionally stage-3 top-1 accuracy.

Usage:
    python examples/benchmark.py \\
        --ref-font fonts/NotoSansSC-Regular.otf \\
        --query-font fonts/NotoSansSC-Regular.otf \\
        --confusables examples/confusables_example.json \\
        --n 2000
"""

from __future__ import annotations

import argparse
import random
import time
from collections import Counter
from pathlib import Path

import numpy as np

from obfuscated_cjk_ocr import (
    Tables,
    build_reference_tables,
    confusables,
    load_tables,
    occupancy_grid,
    recognize,
    render_glyph,
    save_tables,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref-font", required=True, help="Font used to build reference tables")
    parser.add_argument("--query-font", required=True, help="Font used to render query glyphs")
    parser.add_argument("--n", type=int, default=2000, help="Number of query glyphs to test")
    parser.add_argument("--top-k", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--tables-cache", default="_bench_tables.npz",
                        help="Where to cache reference tables (skip rebuild if present)")
    parser.add_argument("--confusables", default=None,
                        help="Optional path to a confusables JSON ruleset")
    args = parser.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)

    if not Path(args.tables_cache).exists():
        print(f"Building reference tables -> {args.tables_cache}")
        tables = build_reference_tables(args.ref_font, progress=True)
        save_tables(tables, args.tables_cache)
    else:
        print(f"Using cached tables: {args.tables_cache}")
        tables = load_tables(args.tables_cache)

    chars = list(map(str, tables.chars))
    sample_chars = random.sample(chars, min(args.n, len(chars)))
    print(f"Testing on {len(sample_chars)} query glyphs from {args.query_font}")

    rules = confusables.load_rules(args.confusables) if args.confusables else None

    correct_s1 = 0
    correct_s2 = 0
    correct_s3 = 0
    confusions: Counter = Counter()
    started = time.time()

    for i, ch in enumerate(sample_chars):
        bitmap = render_glyph(args.query_font, ch)
        if bitmap is None:
            continue

        q_occ = occupancy_grid(bitmap, tables.coarse_gs).reshape(-1)
        hd = np.count_nonzero(tables.occ != q_occ, axis=1)
        top1_s1 = str(tables.chars[int(np.argmin(hd))])
        if top1_s1 == ch:
            correct_s1 += 1

        best_s2, _, _ = recognize(bitmap, tables, top_k=args.top_k)
        if best_s2 == ch:
            correct_s2 += 1

        if rules is not None:
            best_s3, _, _ = recognize(bitmap, tables, top_k=args.top_k,
                                      confusables_rules=rules)
            if best_s3 == ch:
                correct_s3 += 1
            final = best_s3
        else:
            final = best_s2
        if final != ch:
            confusions[(ch, final)] += 1

        if (i + 1) % 200 == 0:
            elapsed = time.time() - started
            line = (f"  {i + 1}/{len(sample_chars)}  "
                    f"s1={correct_s1 / (i + 1):.4f}  "
                    f"s2={correct_s2 / (i + 1):.4f}")
            if rules is not None:
                line += f"  s3={correct_s3 / (i + 1):.4f}"
            line += f"  ({elapsed:.1f}s)"
            print(line)

    n = len(sample_chars)
    print()
    print(f"Stage 1 (occupancy {tables.coarse_gs}x{tables.coarse_gs}) top-1: "
          f"{correct_s1 / n:.4f}  ({correct_s1}/{n})")
    print(f"Stage 2 (cascade through density {tables.fine_gs}x{tables.fine_gs}) top-1: "
          f"{correct_s2 / n:.4f}  ({correct_s2}/{n})")
    if rules is not None:
        print(f"Stage 3 (+ confusables correction) top-1: "
              f"{correct_s3 / n:.4f}  ({correct_s3}/{n})")
    if confusions:
        print("\nMost frequent remaining confusions (truth -> predicted, count):")
        for (truth, pred), cnt in confusions.most_common(10):
            print(f"  {truth} -> {pred}   x{cnt}")


if __name__ == "__main__":
    main()
