#!/usr/bin/env python3
"""
06_figures.py — publication figures into figures/ + results/zone_stats.csv:
  fig_backscatter.png  pre vs during VV gamma-0 (dB) — the flood darkening
  fig_otsu.png         during VV dB histogram with the Otsu threshold
  fig_flood_mask.png   during backscatter with the SAR flood mask overlaid
  fig_agreement.png    TP / FP / FN confusion map vs the GFD reference
  fig_metrics.png      IoU / F1 / precision / recall for the three variants
"""
import json
import os
import sys
import warnings

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import ListedColormap, BoundaryNorm  # noqa: E402

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, read_raster, read_mask_raster, to_db, enhanced_lee,
    otsu_threshold)


def _extent(prof):
    t = prof["transform"]
    w, h = prof["width"], prof["height"]
    return [t.c, t.c + w * t.a, t.f + h * t.e, t.f]


def _vv_db(date):
    power, prof = read_raster(C.sar_path(date, C.PRIMARY_POL))
    db = enhanced_lee(to_db(power), C.LEE_WINDOW, C.LEE_LOOKS)
    return db, prof


def fig_backscatter():
    pre, prof = _vv_db(C.PRE_DATE)
    dur, _ = _vv_db(C.DURING_DATE)
    fig, axes = plt.subplots(1, 2, figsize=(13, 6), sharex=True, sharey=True)
    for ax, img, title in ((axes[0], pre, f"Pre-flood {C.PRE_DATE}"),
                           (axes[1], dur, f"During-flood {C.DURING_DATE}")):
        im = ax.imshow(img, cmap="gray", extent=_extent(prof), vmin=-22, vmax=-3)
        ax.set_title(f"Sentinel-1 VV γ⁰ (dB) — {title}")
        ax.set_xlabel("Easting (m, UTM 46N)")
    axes[0].set_ylabel("Northing (m)")
    fig.colorbar(im, ax=axes, shrink=0.7, label="VV γ⁰ (dB)")
    _save(fig, "fig_backscatter.png", tight=False)


def fig_otsu():
    dur, _ = _vv_db(C.DURING_DATE)
    v = np.clip(dur[np.isfinite(dur)], C.DB_FLOOR, C.DB_CEIL)
    t = otsu_threshold(dur, C.OTSU_BINS, C.DB_FLOOR, C.DB_CEIL)
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.hist(v, bins=200, color="#888", alpha=0.85)
    ax.axvline(t, color="#d7301f", lw=2, label=f"Otsu threshold = {t:.2f} dB")
    ax.axvspan(C.DB_FLOOR, t, color="#2c7fb8", alpha=0.15, label="water (dark)")
    ax.set_xlabel("VV γ⁰ (dB)"); ax.set_ylabel("pixel count")
    ax.set_title(f"Otsu water threshold — during-flood VV ({C.DURING_DATE})")
    ax.legend()
    _save(fig, "fig_otsu.png")


def fig_flood_mask():
    dur, prof = _vv_db(C.DURING_DATE)
    inund = read_mask_raster(C.WATER_DURING)
    refined = read_mask_raster(C.FLOOD_REFINED)
    fig, ax = plt.subplots(figsize=(9, 7))
    ax.imshow(dur, cmap="gray", extent=_extent(prof), vmin=-22, vmax=-3)
    ov = np.zeros((*inund.shape, 4), dtype="float32")
    ov[inund] = (0.17, 0.50, 0.72, 0.45)          # inundation (light blue)
    ov[refined] = (0.11, 0.30, 0.62, 0.75)        # refined flood-only (dark blue)
    ax.imshow(ov, extent=_extent(prof))
    ax.set_title("SAR flood extent (blue) over during-flood VV backscatter")
    ax.set_xlabel("Easting (m)"); ax.set_ylabel("Northing (m)")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(fc="#2c7fb8", label="inundation (Otsu)"),
                       Patch(fc="#1c4d9e", label="refined flood-only")],
              loc="lower left", framealpha=0.9)
    _save(fig, "fig_flood_mask.png")


def fig_agreement():
    a, prof = read_raster(C.AGREEMENT)
    a = np.where(np.isfinite(a), a, 0)
    cmap = ListedColormap(["#00000000", C.AGREE_COLORS[1], C.AGREE_COLORS[2],
                           C.AGREE_COLORS[3]])
    norm = BoundaryNorm([-0.5, 0.5, 1.5, 2.5, 3.5], cmap.N)
    fig, ax = plt.subplots(figsize=(9, 7))
    ax.imshow(a, cmap=cmap, norm=norm, extent=_extent(prof))
    ax.set_title("SAR flood vs Global Flood Database — agreement")
    ax.set_xlabel("Easting (m)"); ax.set_ylabel("Northing (m)")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(fc=C.AGREE_COLORS[k], label=C.AGREE_NAMES[k])
                       for k in (1, 2, 3)], loc="lower left", framealpha=0.9)
    _save(fig, "fig_agreement.png")


def fig_metrics():
    if not os.path.exists(C.METRICS_JSON):
        return
    m = json.load(open(C.METRICS_JSON))
    variants = [("inundation\n(headline)", m["metrics_inundation"]),
                ("change\ndetection", m["metrics_change"]),
                ("refined\nflood-only", m["metrics_refined"])]
    keys = ["iou", "f1", "precision", "recall"]
    colors = ["#1c4d9e", "#2c7fb8", "#7bccc4", "#a8ddb5"]
    x = np.arange(len(variants))
    w = 0.2
    fig, ax = plt.subplots(figsize=(8, 5))
    for i, k in enumerate(keys):
        ax.bar(x + (i - 1.5) * w, [v[k] for _, v in variants], w,
               label=k.upper(), color=colors[i])
    ax.set_xticks(x); ax.set_xticklabels([n for n, _ in variants])
    ax.set_ylim(0, 1); ax.set_ylabel("score")
    ax.set_title("SAR flood mask vs GFD reference — agreement metrics")
    ax.legend(ncol=4, loc="upper right", fontsize=9)
    for i, k in enumerate(("iou",)):
        for xi, (_, v) in enumerate(variants):
            ax.text(xi - 1.5 * w, v[k] + 0.02, f"{v[k]:.2f}", ha="center",
                    fontsize=9, fontweight="bold")
    _save(fig, "fig_metrics.png")


def zone_stats_csv():
    gpkg = os.path.join(C.RESULTS, "zone_stats.gpkg")
    if not os.path.exists(gpkg):
        return
    import geopandas as gpd
    g = gpd.read_file(gpkg)
    cnt = next((c for c in g.columns if c.endswith("count")), None)
    ssum = next((c for c in g.columns if c.endswith("sum")), None)
    if cnt and ssum:
        px_km2 = (C.TARGET_RES ** 2) / 1e6
        g["flood_km2"] = (g[ssum].fillna(0) * px_km2).round(2)
        g["flood_frac"] = (g[ssum] / g[cnt].replace(0, np.nan)).round(4)
        out = g.drop(columns="geometry")[["id", "flood_km2", "flood_frac"]]
        out = out[out["flood_km2"] > 0].sort_values("flood_km2", ascending=False)
        out.to_csv(C.ZONE_STATS_CSV, index=False)
        log(f"zone stats -> {C.ZONE_STATS_CSV} ({len(out)} flooded 10 km cells)")


def ensure_flood_polygons():
    """Fallback: if qgis_process_vector.sh did not run (QGIS absent), polygonize
    the refined flood mask with rasterio so the vector deliverable still exists."""
    if os.path.exists(C.FLOOD_EXTENT_GPKG):
        return
    import rasterio
    from rasterio.features import shapes
    import geopandas as gpd
    from shapely.geometry import shape
    with rasterio.open(C.FLOOD_REFINED) as src:
        arr = src.read(1)
        mask = arr == 1
        crs = src.crs
        geoms = [{"geometry": shape(g), "properties": {"flood": int(v)}}
                 for g, v in shapes(arr, mask=mask, transform=src.transform)]
    if not geoms:
        return
    gdf = gpd.GeoDataFrame.from_features(geoms, crs=crs)
    gdf.to_file(C.FLOOD_EXTENT_GPKG, driver="GPKG")
    log(f"flood polygons (rasterio fallback) -> {C.FLOOD_EXTENT_GPKG} "
        f"({len(gdf)} features)")


def _save(fig, name, tight=True):
    path = os.path.join(C.FIGURES, name)
    if tight:
        fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    log(f"saved {path}")


def main() -> int:
    step_header("06 — figures")
    fig_backscatter()
    fig_otsu()
    fig_flood_mask()
    fig_agreement()
    fig_metrics()
    zone_stats_csv()
    ensure_flood_polygons()
    return 0


if __name__ == "__main__":
    sys.exit(main())
