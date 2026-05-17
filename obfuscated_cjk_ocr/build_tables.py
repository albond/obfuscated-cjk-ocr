"""Build, save, and load the reference :class:`Tables`.

Public surface:
    build_reference_tables(reference_font_path, ...) -> Tables
    save_tables(tables, path)
    load_tables(path) -> Tables
    export_tables_for_js(tables, path) -> writes a compact binary readable
                                          by the bundled Chrome extension
"""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

from .ocr import Tables, density_grid, occupancy_grid, render_glyph


JS_FORMAT_MAGIC = b"OCFO"
JS_FORMAT_VERSION = 1


CJK_UNIFIED = (0x4E00, 0x9FFF)
CJK_EXT_A = (0x3400, 0x4DBF)


def build_reference_tables(
    reference_font_path: str,
    *,
    coarse_gs: int = 12,
    fine_gs: int = 16,
    include_ext_a: bool = False,
    max_chars: int | None = None,
    progress: bool = False,
) -> Tables:
    """Render every CJK character from *reference_font_path*, compute occupancy
    and density grids, and return a :class:`Tables` instance ready for use
    with :func:`recognize`.

    Args:
        reference_font_path: Path to an ``.otf`` / ``.ttf`` reference font
            such as Noto Sans SC.
        coarse_gs: Side length of the binary occupancy grid (Stage-1 feature).
        fine_gs: Side length of the float density grid (Stage-2 feature).
        include_ext_a: Also iterate CJK Extension A (U+3400..U+4DBF). Adds
            roughly 6 500 entries.
        max_chars: Stop after this many characters. Useful for quick
            experiments.
        progress: Print a one-line progress every 1 000 rendered glyphs.

    Returns:
        A :class:`Tables` with ``len(tables)`` entries.
    """
    if not Path(reference_font_path).exists():
        raise FileNotFoundError(f"Font not found: {reference_font_path}")

    ranges = [CJK_UNIFIED]
    if include_ext_a:
        ranges.append(CJK_EXT_A)

    chars: list[str] = []
    occs: list[np.ndarray] = []
    dens: list[np.ndarray] = []

    for start, end in ranges:
        for cp in range(start, end + 1):
            if max_chars is not None and len(chars) >= max_chars:
                break
            ch = chr(cp)
            bitmap = render_glyph(reference_font_path, ch)
            if bitmap is None:
                continue
            chars.append(ch)
            occs.append(occupancy_grid(bitmap, coarse_gs).reshape(-1))
            dens.append(density_grid(bitmap, fine_gs).reshape(-1))
            if progress and len(chars) % 1000 == 0:
                print(f"  rendered {len(chars)} glyphs...")
        if max_chars is not None and len(chars) >= max_chars:
            break

    return Tables(
        chars=np.array(chars),
        coarse_gs=coarse_gs,
        fine_gs=fine_gs,
        occ=np.stack(occs).astype(np.uint8),
        den=np.stack(dens).astype(np.float32),
    )


def save_tables(tables: Tables, path: str) -> None:
    """Serialise *tables* to a compressed ``.npz`` archive at *path*."""
    np.savez_compressed(
        path,
        chars=tables.chars,
        coarse_gs=np.array(tables.coarse_gs),
        fine_gs=np.array(tables.fine_gs),
        occ=tables.occ,
        den=tables.den,
    )


def load_tables(path: str) -> Tables:
    """Load a :class:`Tables` previously written by :func:`save_tables`.

    Also accepts the legacy schema (keyed ``occ_{gs}`` / ``den_{gs}``) for
    backwards compatibility with earlier table files.
    """
    data = np.load(path)
    if "occ" in data:
        return Tables(
            chars=data["chars"],
            coarse_gs=int(data["coarse_gs"]),
            fine_gs=int(data["fine_gs"]),
            occ=data["occ"],
            den=data["den"],
        )
    # Legacy layout: keys like "occ_12" / "den_16"
    occ_keys = [k for k in data.files if k.startswith("occ_")]
    den_keys = [k for k in data.files if k.startswith("den_")]
    if not occ_keys or not den_keys:
        raise ValueError(f"Unrecognised tables archive: {path}")
    coarse_gs = int(occ_keys[0].split("_")[1])
    fine_gs = int(den_keys[0].split("_")[1])
    return Tables(
        chars=data["chars"],
        coarse_gs=coarse_gs,
        fine_gs=fine_gs,
        occ=data[occ_keys[0]],
        den=data[den_keys[0]],
    )


def export_tables_for_js(tables: Tables, path: str) -> None:
    """Write *tables* to a compact binary format readable from JavaScript.

    Designed for use by the bundled Chrome extension. Layout (little-endian):

        offset  size  field
        0       4     magic bytes ``b"OCFO"``
        4       1     format version (currently 1)
        5       1     coarse_gs
        6       1     fine_gs
        7       4     count (uint32)
        11      —     ``count`` records, each:
                          4 B  codepoint (uint32)
                          B B  packed occupancy bits, where
                               ``B = ceil(coarse_gs**2 / 8)``
                          C B  density grid, ``C = fine_gs**2`` bytes,
                               each cell quantised to uint8 [0, 255]

    For typical ``coarse_gs=12`` / ``fine_gs=16`` the per-entry size is
    278 bytes (4 + 18 + 256), so 30 000 entries ≈ 8.3 MB.

    The density grid is quantised to 8-bit precision — sufficient for
    Stage-2 L2 re-ranking (sub-percent accuracy impact in the synthetic
    benchmark) and 4× smaller than float32.
    """
    coarse_gs = tables.coarse_gs
    fine_gs = tables.fine_gs
    occ_bytes_per_entry = (coarse_gs * coarse_gs + 7) // 8
    den_bytes_per_entry = fine_gs * fine_gs
    n = len(tables)

    den_u8 = np.clip(np.round(tables.den * 255.0), 0, 255).astype(np.uint8)

    with open(path, "wb") as fp:
        fp.write(JS_FORMAT_MAGIC)
        fp.write(bytes([JS_FORMAT_VERSION, coarse_gs, fine_gs]))
        fp.write(struct.pack("<I", n))

        for i in range(n):
            ch = str(tables.chars[i])
            fp.write(struct.pack("<I", ord(ch)))

            packed = bytearray(occ_bytes_per_entry)
            row = tables.occ[i]
            for b in range(coarse_gs * coarse_gs):
                if row[b]:
                    packed[b >> 3] |= 1 << (b & 7)
            fp.write(bytes(packed))
            fp.write(den_u8[i].tobytes())
