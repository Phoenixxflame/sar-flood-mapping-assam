#!/usr/bin/env python3
"""
05_validate.py — validate the SAR flood mask against the independent Global Flood
Database reference (the verifiable centrepiece).

On the common 30 m grid, within the GFD observation (cloud-free) mask, compares
three SAR products against GFD 'flooded' (MODIS-derived inundation):
  * inundation     : during-image Otsu water              <- HEADLINE
  * change         : during \\ pre (change detection)
  * flood_refined  : inundation minus permanent-water/slope/HAND

Reports IoU, F1, overall accuracy, precision, recall and kappa for each, plus the
Otsu thresholds. Writes an agreement raster (1=TP, 2=FP, 3=FN) for the HEADLINE
mask -> data/processed/agreement.tif. Metrics -> results/metrics.json.
"""
import json
import os
import sys

import numpy as np
import rasterio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, read_mask_raster, binary_metrics)


def main() -> int:
    step_header("05 — validate SAR flood mask vs Global Flood Database")
    for p in (C.WATER_DURING, C.FLOOD_CHANGE, C.FLOOD_REFINED, C.GFD_FLOOD,
              C.GFD_VALID):
        require(os.path.exists(p), f"missing {p} — run earlier steps first")

    ref = read_mask_raster(C.GFD_FLOOD)
    observed = read_mask_raster(C.GFD_VALID)     # MODIS cloud-free observation
    inund = read_mask_raster(C.WATER_DURING)     # headline
    change = read_mask_raster(C.FLOOD_CHANGE)
    refined = read_mask_raster(C.FLOOD_REFINED)

    with rasterio.open(C.WATER_DURING) as src:
        sar_valid = src.read(1) != src.nodata
    valid = sar_valid & observed

    m_inund = binary_metrics(inund, ref, valid)
    m_change = binary_metrics(change, ref, valid)
    m_ref = binary_metrics(refined, ref, valid)

    th = json.load(open(os.path.join(C.RESULTS, "thresholds.json"))) \
        if os.path.exists(os.path.join(C.RESULTS, "thresholds.json")) else {}

    px_km2 = (C.TARGET_RES ** 2) / 1e6
    metrics = {
        "study_area": C.STUDY_AREA,
        "event": "August 2017 South Asia floods (DFO 4508)",
        "pre_date": C.PRE_DATE, "during_date": C.DURING_DATE,
        "sensor": "Sentinel-1 RTC gamma-0 (VV), Microsoft Planetary Computer",
        "reference": "Global Flood Database v1.4 (Tellman et al. 2021), MODIS 250 m",
        "crs": C.TARGET_CRS, "resolution_m": C.TARGET_RES,
        "polarization": C.PRIMARY_POL.upper(),
        "otsu_db_pre": th.get("otsu_db_pre"),
        "otsu_db_during": th.get("otsu_db_during"),
        "valid_cells": int(valid.sum()),
        "reference_flood_km2": round(float((ref & valid).sum()) * px_km2, 1),
        "sar_inundation_km2": round(float((inund & valid).sum()) * px_km2, 1),
        "sar_flood_refined_km2": round(float((refined & valid).sum()) * px_km2, 1),
        # headline == inundation mask
        "iou": m_inund["iou"], "f1": m_inund["f1"],
        "overall_accuracy": m_inund["overall_accuracy"],
        "precision": m_inund["precision"], "recall": m_inund["recall"],
        "kappa": m_inund["kappa"],
        "metrics_inundation": m_inund,
        "metrics_change": m_change,
        "metrics_refined": m_ref,
    }
    with open(C.METRICS_JSON, "w") as f:
        json.dump(metrics, f, indent=2)

    log(f"Otsu VV dB threshold (during) : {metrics['otsu_db_during']} dB")
    log(f"reference flood (GFD)   : {metrics['reference_flood_km2']} km²")
    log(f"SAR inundation (during) : {metrics['sar_inundation_km2']} km²")
    log("                         IoU     F1     OA    Prec   Recall  kappa")
    for name, m in (("inundation (HEADLINE)", m_inund),
                    ("change detection", m_change),
                    ("refined flood-only", m_ref)):
        log(f"  {name:22s}: {m['iou']:.3f}  {m['f1']:.3f}  "
            f"{m['overall_accuracy']:.3f}  {m['precision']:.3f}  "
            f"{m['recall']:.3f}  {m['kappa']:.3f}")
    log(f"metrics -> {C.METRICS_JSON}")

    # agreement raster for the HEADLINE inundation mask: 1=TP, 2=FP, 3=FN
    agree = np.zeros(valid.shape, dtype="uint8")
    agree[(inund & ref) & valid] = 1
    agree[(inund & ~ref) & valid] = 2
    agree[(~inund & ref) & valid] = 3
    with rasterio.open(C.WATER_DURING) as src:
        prof = src.profile.copy()
    prof.update(count=1, dtype="uint8", nodata=0, compress="deflate", tiled=True)
    with rasterio.open(C.AGREEMENT, "w", **prof) as dst:
        dst.write(agree, 1)
    log(f"agreement (TP/FP/FN) -> {C.AGREEMENT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
