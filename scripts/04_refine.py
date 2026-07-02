#!/usr/bin/env python3
"""
04_refine.py — refine the SAR inundation mask into a physically-plausible
flood-only extent (the real quality step). Starting from the during-image Otsu
inundation mask (water_during):

  * remove PERMANENT open water   (JRC occurrence >= threshold) — isolates the
    NEW flood above the normal river/lake baseline;
  * remove STEEP slopes           (slope > SLOPE_MAX_DEG) — dark returns there
    are radar shadow / layover, never standing water;
  * remove cells high above drainage (HAND > HAND_MAX_M) — cannot be river flood.

Writes data/processed/flood_refined.tif (0/1) and reports how many pixels each
rule removed, so the refinement is auditable. NOTE (see README): against the
coarse, cloud-limited MODIS reference this conservative flood-only extent scores
a lower raw overlap than the full inundation mask, because MODIS cannot separate
permanent channel water from flood; the refinement's value is physical
correctness, and its metrics are reported alongside for transparency.
"""
import os
import sys

import numpy as np
import rasterio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_raster, read_mask_raster)


def main() -> int:
    step_header("04 — refine inundation into flood-only (perm water, slope, HAND)")
    require(os.path.exists(C.WATER_DURING), "run scripts/03_water_detect.py first")
    require(os.path.exists(C.SLOPE) and os.path.exists(C.HAND)
            and os.path.exists(C.PERM_WATER),
            "terrain layers missing — run scripts/02_terrain.py first")

    with rasterio.open(C.WATER_DURING) as src:
        raw = src.read(1)
        nod = src.nodata
        prof = src.profile.copy()
    valid = raw != nod
    flood = (raw == 1) & valid
    px_km2 = (C.TARGET_RES ** 2) / 1e6

    perm = read_mask_raster(C.PERM_WATER)
    slope, _ = read_raster(C.SLOPE)
    hand, _ = read_raster(C.HAND)

    n0 = int(flood.sum())
    steep = np.isfinite(slope) & (slope > C.SLOPE_MAX_DEG)
    high = np.isfinite(hand) & (hand > C.HAND_MAX_M)

    removed_perm = int((flood & perm).sum())
    removed_slope = int((flood & ~perm & steep).sum())
    removed_hand = int((flood & ~perm & ~steep & high).sum())

    refined = flood & ~perm & ~steep & ~high
    n1 = int(refined.sum())

    log(f"inundation (during)  : {n0:>9d} px  {n0*px_km2:8.1f} km²")
    log(f"  - permanent water  : -{removed_perm:>8d} px")
    log(f"  - steep (>{C.SLOPE_MAX_DEG:.0f}°)      : -{removed_slope:>8d} px")
    log(f"  - high HAND (>{C.HAND_MAX_M:.0f} m) : -{removed_hand:>8d} px")
    log(f"flood-only (refined) : {n1:>9d} px  {n1*px_km2:8.1f} km²  "
        f"({100*(n0-n1)/max(n0,1):.1f}% removed)")

    out = np.where(valid, refined.astype("uint8"), 255).astype("uint8")
    prof.update(count=1, dtype="uint8", nodata=255, compress="deflate", tiled=True)
    with rasterio.open(C.FLOOD_REFINED, "w", **prof) as dst:
        dst.write(out, 1)
    log(f"refined flood-only mask -> {C.FLOOD_REFINED}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
