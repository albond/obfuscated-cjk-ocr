"""Stage-3 region-targeted correction for visually-similar character pairs.

A small number of CJK character pairs are visually almost indistinguishable
at the resolutions used by the main cascade (12x12 occupancy / 16x16
density). For these, a single discriminating feature — the ink density in
a specific *region* of the glyph — can decide between the two.

This module provides:

* a fixed set of named regions (``top_quarter``, ``bottom_left``, ``centre``,
  …) as fractional bounding-box rectangles;
* :func:`region_density(bitmap, region_name)` — mean ink value in that region;
* :func:`apply(prediction, bitmap, rules)` — look up the cascade's prediction
  in a rule table and possibly override it;
* :func:`load_rules(path)` — read a JSON ruleset.

Rule schema (one entry per confusable pair)::

    {
      "primary":     "日",        // what the cascade returned
      "alternative": "曰",        // what may be preferred instead
      "region":      "centre",    // which region to measure
      "threshold":   0.40,        // density threshold
      "prefer_alternative_when_below": true,
      "note":        "free-form comment"   // optional
    }

If the cascade returned *primary* and the density of *region* falls on the
"alternative" side of *threshold*, the prediction is changed to *alternative*.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


REGIONS: dict[str, tuple[float, float, float, float]] = {
    "top_quarter":    (0.00, 0.25, 0.00, 1.00),
    "bottom_quarter": (0.75, 1.00, 0.00, 1.00),
    "left_quarter":   (0.00, 1.00, 0.00, 0.25),
    "right_quarter":  (0.00, 1.00, 0.75, 1.00),
    "top_half":       (0.00, 0.50, 0.00, 1.00),
    "bottom_half":    (0.50, 1.00, 0.00, 1.00),
    "left_half":      (0.00, 1.00, 0.00, 0.50),
    "right_half":     (0.00, 1.00, 0.50, 1.00),
    "top_left":       (0.00, 0.50, 0.00, 0.50),
    "top_right":      (0.00, 0.50, 0.50, 1.00),
    "bottom_left":    (0.50, 1.00, 0.00, 0.50),
    "bottom_right":   (0.50, 1.00, 0.50, 1.00),
    "centre":         (0.25, 0.75, 0.25, 0.75),
}


def region_density(bitmap: np.ndarray, region_name: str) -> float:
    """Mean ink density (in [0, 1]) of *region_name* within *bitmap*'s bbox."""
    if region_name not in REGIONS:
        raise KeyError(f"Unknown region: {region_name}")
    y0f, y1f, x0f, x1f = REGIONS[region_name]
    h, w = bitmap.shape
    y0, y1 = int(y0f * h), max(int(y1f * h), int(y0f * h) + 1)
    x0, x1 = int(x0f * w), max(int(x1f * w), int(x0f * w) + 1)
    patch = bitmap[y0:y1, x0:x1]
    return float(patch.mean()) if patch.size > 0 else 0.0


def apply(prediction: str, query_bitmap: np.ndarray, rules: list[dict]) -> str:
    """Apply confusables correction to *prediction*.

    Returns the (possibly overridden) character. If no rule applies, returns
    *prediction* unchanged.
    """
    for rule in rules:
        if rule.get("primary") != prediction:
            continue
        d = region_density(query_bitmap, rule["region"])
        prefer_below = bool(rule.get("prefer_alternative_when_below", True))
        if prefer_below and d < rule["threshold"]:
            return rule["alternative"]
        if (not prefer_below) and d > rule["threshold"]:
            return rule["alternative"]
    return prediction


def load_rules(path: str | Path) -> list[dict]:
    """Load a JSON file containing a list of confusables rules."""
    with open(path, encoding="utf-8") as fp:
        rules = json.load(fp)
    if not isinstance(rules, list):
        raise ValueError("Rules file must contain a JSON array")
    return rules
