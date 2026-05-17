"""Identify which of several candidate reference fonts visually matches an
obfuscated font.

Usage:
    python examples/01_identify_font.py \\
        --obfuscated path/to/obfuscated.woff2 \\
        --candidates fonts/NotoSansSC-Regular.otf fonts/NotoSerifSC-Regular.otf
"""

from __future__ import annotations

import argparse
from pathlib import Path

from obfuscated_cjk_ocr import find_closest_font


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obfuscated", required=True,
                        help=".otf/.ttf/.woff/.woff2 with unknown glyphs")
    parser.add_argument("--candidates", nargs="+", required=True,
                        help="Reference font paths to test against")
    parser.add_argument("--sample-glyphs", type=int, default=30,
                        help="How many glyphs of the obfuscated font to sample")
    parser.add_argument("--candidate-glyphs", type=int, default=800,
                        help="How many CJK glyphs to load per candidate")
    args = parser.parse_args()

    best, scores = find_closest_font(
        args.obfuscated,
        args.candidates,
        sample_glyphs=args.sample_glyphs,
        candidate_glyphs=args.candidate_glyphs,
    )

    print(f"Obfuscated font: {Path(args.obfuscated).name}")
    print(f"Compared against {len(args.candidates)} candidates "
          f"on {args.sample_glyphs} sampled glyphs.\n")
    print("Ranking (smaller mean nearest-neighbour distance = better match):")
    for path, score in sorted(scores.items(), key=lambda kv: kv[1]):
        marker = "   <-- best" if path == best else ""
        print(f"  {Path(path).name:40s}  {score:.4f}{marker}")


if __name__ == "__main__":
    main()
