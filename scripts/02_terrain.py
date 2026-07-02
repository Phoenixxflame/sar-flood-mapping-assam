#!/usr/bin/env python3
"""
02_terrain.py — terrain layers for the flood REFINE step (04):

  * slope.tif  : from qgis_process gdal:slope if present (see
                 qgis_process_terrain.sh); else a numpy gradient fallback.
  * hand.tif   : Height Above Nearest Drainage (pysheds D8 + drainage network),
                 the vertical distance from each cell down to the nearest channel.
                 Flood water sits at low HAND; high-HAND cells cannot be river
                 flood, so masking them removes shadow/dry false positives.
  * perm_water.tif : permanent open water = JRC occurrence >= threshold (0/1).

All outputs are on the canonical 30 m grid (data/processed/dem_utm.tif).
"""
import os
import sys
import warnings

import numpy as np
import rasterio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_raster, write_raster, patch_numpy_compat)

JRC_OCCURRENCE = os.path.join(C.PROC, "jrc_occurrence.tif")


def ensure_slope() -> None:
    """Use the qgis_process slope if available; else numpy gradient fallback."""
    if os.path.exists(C.SLOPE):
        log(f"slope present (qgis_process): {C.SLOPE}")
        return
    log("slope.tif missing (qgis_process not run) — numpy gradient fallback.")
    dem, prof = read_raster(C.DEM)
    gy, gx = np.gradient(np.where(np.isfinite(dem), dem, np.nan), C.TARGET_RES)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    write_raster(C.SLOPE, slope.astype("float32"), prof)
    log(f"slope (numpy) -> {C.SLOPE}")


def compute_hand() -> None:
    if os.path.exists(C.HAND):
        log(f"HAND present: {C.HAND}")
        return
    patch_numpy_compat()
    from pysheds.grid import Grid

    log("computing HAND (pysheds D8: fill -> flowdir -> accumulation -> HAND)")
    grid = Grid.from_raster(C.DEM)
    dem = grid.read_raster(C.DEM)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        pit_filled = grid.fill_pits(dem)
        flooded = grid.fill_depressions(pit_filled)
        inflated = grid.resolve_flats(flooded)
        fdir = grid.flowdir(inflated)
        acc = grid.accumulation(fdir)
        # drainage network = cells above the accumulation threshold
        hand = grid.compute_hand(fdir, inflated, acc > C.HAND_ACCUM_CELLS)

    arr = np.array(hand, dtype="float32")
    arr[~np.isfinite(arr)] = np.nan
    arr[arr < 0] = 0.0
    # Edge cells whose flow never reaches a mapped channel (tile-boundary sinks)
    # get spuriously huge HAND. They are unambiguously high ground, well above the
    # flood mask's HAND_MAX_M cutoff; clamp to keep the raster sane for display.
    hand_cap = 500.0
    n_capped = int(np.sum(np.isfinite(arr) & (arr > hand_cap)))
    arr[arr > hand_cap] = hand_cap
    with rasterio.open(C.DEM) as src:
        prof = src.profile.copy()
    write_raster(C.HAND, arr, prof)
    finite = arr[np.isfinite(arr)]
    log(f"HAND -> {C.HAND}  (0..{finite.max():.0f} m, {n_capped} edge cells "
        f"capped; drainage accum > {C.HAND_ACCUM_CELLS} cells)")


def build_perm_water() -> None:
    if os.path.exists(C.PERM_WATER):
        log(f"permanent water present: {C.PERM_WATER}")
        return
    require(os.path.exists(JRC_OCCURRENCE),
            "jrc_occurrence.tif missing — run scripts/01_fetch_data.py")
    occ, prof = read_raster(JRC_OCCURRENCE)
    perm = (occ >= C.PERM_OCCURRENCE_PCT).astype("uint8")
    prof.update(dtype="uint8", nodata=255)
    with rasterio.open(C.PERM_WATER, "w", **{**prof, "count": 1,
                       "compress": "deflate", "tiled": True}) as dst:
        dst.write(perm, 1)
    log(f"permanent water (JRC occurrence >= {C.PERM_OCCURRENCE_PCT:.0f}%) -> "
        f"{C.PERM_WATER}  ({100*perm.mean():.2f}% of AOI)")


def main() -> int:
    step_header("02 — terrain layers (slope, HAND, permanent water)")
    ensure_slope()
    compute_hand()
    build_perm_water()
    return 0


if __name__ == "__main__":
    sys.exit(main())
