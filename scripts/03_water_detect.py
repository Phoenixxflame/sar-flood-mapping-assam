#!/usr/bin/env python3
"""
03_water_detect.py — the core water-detection step (Otsu thresholding + change).

For the pre-flood and during-flood Sentinel-1 VV gamma-0:
  1. convert linear power -> dB;
  2. reduce residual speckle with an enhanced-Lee filter (the 10->30 m resample
     already multilooked ~9 looks);
  3. classify open water with **Otsu's automatic threshold** on the VV dB
     histogram (water is specular -> low backscatter). The threshold is recorded.

Flood-only extent (change detection):
     flood_raw = water(during) AND NOT water(pre)
i.e. cells that became water during the event but were dry before — this removes
rivers/lakes/ponds that were already there. Refinement (permanent water, slope,
HAND) happens in 04. Thresholds are written to results/thresholds.json.
"""
import json
import os
import sys

import numpy as np
import rasterio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_raster, write_raster, to_db, enhanced_lee,
    otsu_threshold)

THRESHOLDS_JSON = os.path.join(C.RESULTS, "thresholds.json")


def _prep_db(date: str):
    """Load VV power -> dB -> enhanced-Lee filtered dB (clamped for Otsu)."""
    power, prof = read_raster(C.sar_path(date, C.PRIMARY_POL))
    db = to_db(power)
    db = enhanced_lee(db, size=C.LEE_WINDOW, looks=C.LEE_LOOKS)
    db = np.clip(db, C.DB_FLOOR, C.DB_CEIL)
    db[~np.isfinite(power)] = np.nan
    return db, prof


def _write_mask(path: str, mask: np.ndarray, valid: np.ndarray, prof: dict) -> None:
    out = np.where(valid, mask.astype("uint8"), 255).astype("uint8")
    p = prof.copy()
    p.update(count=1, dtype="uint8", nodata=255, compress="deflate", tiled=True)
    with rasterio.open(path, "w", **p) as dst:
        dst.write(out, 1)


def main() -> int:
    step_header("03 — water detection (Otsu thresholding + change)")
    require(os.path.exists(C.sar_path(C.PRE_DATE, C.PRIMARY_POL)),
            "SAR mosaics missing — run scripts/01_fetch_data.py")

    pre_db, prof = _prep_db(C.PRE_DATE)
    dur_db, _ = _prep_db(C.DURING_DATE)
    valid = np.isfinite(pre_db) & np.isfinite(dur_db)

    t_pre = otsu_threshold(pre_db, C.OTSU_BINS, C.DB_FLOOR, C.DB_CEIL)
    t_dur = otsu_threshold(dur_db, C.OTSU_BINS, C.DB_FLOOR, C.DB_CEIL)
    log(f"Otsu VV dB threshold — pre-flood  : {t_pre:.2f} dB")
    log(f"Otsu VV dB threshold — during-flood: {t_dur:.2f} dB")

    water_pre = valid & (pre_db < t_pre)
    water_during = valid & (dur_db < t_dur)         # headline SAR inundation extent
    flood_change = water_during & ~water_pre        # new water (change detection)

    _write_mask(C.WATER_PRE, water_pre, valid, prof)
    _write_mask(C.WATER_DURING, water_during, valid, prof)
    _write_mask(C.FLOOD_CHANGE, flood_change, valid, prof)

    px_km2 = (C.TARGET_RES ** 2) / 1e6
    log(f"open water pre      : {water_pre.sum():>9d} px  "
        f"{water_pre.sum()*px_km2:8.1f} km²")
    log(f"inundation (during) : {water_during.sum():>9d} px  "
        f"{water_during.sum()*px_km2:8.1f} km²   <- headline SAR flood mask")
    log(f"change (during\\pre) : {flood_change.sum():>9d} px  "
        f"{flood_change.sum()*px_km2:8.1f} km²")
    if water_pre.sum() > 0.5 * water_during.sum():
        log("NOTE: pre-flood scene already carries substantial water — the 2017")
        log("      event built up over weeks, so change detection under-detects;")
        log("      the headline uses the during-image inundation mask. See README.")

    with open(THRESHOLDS_JSON, "w") as f:
        json.dump({
            "polarization": C.PRIMARY_POL.upper(),
            "otsu_db_pre": round(t_pre, 3),
            "otsu_db_during": round(t_dur, 3),
            "pre_date": C.PRE_DATE, "during_date": C.DURING_DATE,
            "water_pre_px": int(water_pre.sum()),
            "water_during_px": int(water_during.sum()),
            "flood_change_px": int(flood_change.sum()),
        }, f, indent=2)
    log(f"thresholds -> {THRESHOLDS_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
