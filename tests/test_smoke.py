#!/usr/bin/env python3
"""
Smoke tests for the Sentinel-1 SAR flood-mapping pipeline. Run after run_all.sh:

    python -m pytest tests/ -q      # or:  python tests/test_smoke.py

Checks the contract of every output, not exact values: SAR mosaics and masks on
the right grid/CRS, mask codes valid, the Otsu thresholds recorded and physically
sane (water darker than land), metrics present and better than chance, the
reference present, the flood polygons produced, and the web map a real Leaflet.
"""
import json
import os
import sys

import numpy as np
import rasterio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402


def test_analysis_grid():
    assert os.path.exists(C.DEM)
    with rasterio.open(C.DEM) as src:
        assert src.crs.to_epsg() == 32646, f"CRS {src.crs} != 32646"
        assert abs(src.res[0] - C.TARGET_RES) < 1e-6


def test_sar_mosaics_on_grid():
    with rasterio.open(C.DEM) as dem:
        shape = (dem.width, dem.height)
    for date in (C.PRE_DATE, C.DURING_DATE):
        for pol in C.S1_POLARIZATIONS:
            p = C.sar_path(date, pol)
            assert os.path.exists(p), f"missing SAR mosaic {p}"
            with rasterio.open(p) as src:
                assert src.crs.to_epsg() == 32646
                assert (src.width, src.height) == shape
                a = src.read(1)
                v = a[a != src.nodata]
                assert v.size and np.nanmin(v) >= 0, "gamma-0 power must be >= 0"


def test_masks_binary():
    for p in (C.WATER_DURING, C.WATER_PRE, C.FLOOD_CHANGE, C.FLOOD_REFINED):
        assert os.path.exists(p), f"missing mask {p}"
        with rasterio.open(p) as src:
            a = src.read(1)
            codes = set(np.unique(a).tolist()) - {src.nodata}
            assert codes.issubset({0, 1}), f"{p} not binary: {codes}"
            assert src.crs.to_epsg() == 32646


def test_thresholds_physical():
    tp = os.path.join(C.RESULTS, "thresholds.json")
    assert os.path.exists(tp)
    th = json.load(open(tp))
    # Otsu water/land split should sit in a sensible SAR dB range.
    for k in ("otsu_db_pre", "otsu_db_during"):
        assert -25.0 < th[k] < -5.0, f"{k}={th[k]} dB implausible"


def test_metrics_sane():
    assert os.path.exists(C.METRICS_JSON)
    m = json.load(open(C.METRICS_JSON))
    for k in ("iou", "f1", "overall_accuracy", "precision", "recall"):
        assert 0.0 <= m[k] <= 1.0, f"{k} out of range"
    assert m["iou"] > 0.2, "headline IoU no better than trivial"
    assert m["f1"] > 0.3, "headline F1 too low"
    # the three reported variants must all be present
    for v in ("metrics_inundation", "metrics_change", "metrics_refined"):
        assert v in m and "iou" in m[v]
    assert m["otsu_db_during"] is not None


def test_agreement_codes():
    assert os.path.exists(C.AGREEMENT)
    with rasterio.open(C.AGREEMENT) as src:
        codes = set(np.unique(src.read(1)).tolist())
    assert codes.issubset({0, 1, 2, 3}), f"bad agreement codes: {codes}"
    assert {1, 2, 3} & codes, "agreement raster empty"


def test_reference_present():
    assert os.path.exists(C.GFD_FLOOD) and os.path.exists(C.GFD_VALID)
    with rasterio.open(C.GFD_FLOOD) as src:
        assert (src.read(1) == 1).any(), "reference flood mask empty"


def test_flood_polygons():
    # qgis_process (or the rasterio fallback) must have produced flood polygons.
    assert os.path.exists(C.FLOOD_EXTENT_GPKG), "flood_extent.gpkg missing"
    import geopandas as gpd
    g = gpd.read_file(C.FLOOD_EXTENT_GPKG)
    assert len(g) > 0 and g.crs.to_epsg() == 32646


def test_web_map_non_empty():
    idx = os.path.join(C.WEB, "index.html")
    assert os.path.exists(idx) and os.path.getsize(idx) > 0
    assert "leaflet" in open(idx, encoding="utf-8").read().lower()


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failures += 1
                print(f"FAIL {name}: {e}")
            except Exception as e:  # noqa: BLE001
                failures += 1
                print(f"ERROR {name}: {e}")
    print(f"\n{'OK' if failures == 0 else 'FAILURES: ' + str(failures)}")
    sys.exit(1 if failures else 0)
