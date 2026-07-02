#!/usr/bin/env python3
"""
01_fetch_data.py — acquire all open data (cached) and put it on one analysis grid.

  1. DEM (REQUIRED): AWS Terrain Tiles "Skadi" SRTM 30 m, mosaicked + clipped to
     the AOI -> data/raw/dem.tif (EPSG:4326), reprojected to EPSG:32646 @ 30 m
     -> data/processed/dem_utm.tif (the canonical grid everything aligns to).
  2. Sentinel-1 RTC gamma-0 (REQUIRED): ANALYSIS-READY backscatter from the
     Microsoft Planetary Computer (key-free; terrain-corrected + calibrated —
     the SNAP/GEE-equivalent product). Pre-flood and during-flood, VV+VH, same
     relative orbit; mosaicked and multilooked onto the 30 m grid.
  3. Reference flood (REQUIRED for validation): Global Flood Database v1.4 event
     raster -> data/raw/gfd_event.tif; the 'flooded' band on the grid.
  4. Permanent water: JRC Global Surface Water 'occurrence' on the grid.

Idempotent: anything already present is reused, never re-downloaded.
"""
import gzip
import os
import sys
import warnings

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.merge import merge
from rasterio.warp import calculate_default_transform, reproject, transform_bounds
from rasterio.windows import from_bounds

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import (  # noqa: E402
    step_header, log, require, write_raster, warp_to_grid, download_file,
    mpc_search, mpc_sign, NODATA)

# GDAL tuning for the remote COG reads (slow/bursty links)
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "120")
os.environ.setdefault("GDAL_HTTP_MULTIRANGE", "YES")
os.environ.setdefault("GDAL_HTTP_MERGE_CONSECUTIVE_RANGES", "YES")
os.environ.setdefault("VSI_CACHE", "TRUE")

JRC_OCCURRENCE = os.path.join(C.PROC, "jrc_occurrence.tif")
AOI = (C.AOI["west"], C.AOI["south"], C.AOI["east"], C.AOI["north"])


# --------------------------------------------------------------------------- #
# 1. DEM -> canonical analysis grid
# --------------------------------------------------------------------------- #
def fetch_dem() -> None:
    if os.path.exists(C.DEM_RAW):
        log(f"DEM cached: {C.DEM_RAW}")
        return
    tile_paths = []
    for tile in C.SKADI_TILES:
        hgt = os.path.join(C.RAW, f"{tile}.hgt")
        if not os.path.exists(hgt):
            gz = hgt + ".gz"
            url = C.SKADI_URL.format(row=tile[:3], tile=tile)
            require(download_file(url, gz), f"could not download DEM tile {tile}")
            with gzip.open(gz, "rb") as fin, open(hgt, "wb") as fout:
                fout.write(fin.read())
            os.remove(gz)
        tile_paths.append(hgt)

    srcs = [rasterio.open(p) for p in tile_paths]
    mosaic, transform = merge(srcs)
    meta = srcs[0].meta.copy()
    for s in srcs:
        s.close()

    full_h, full_w = mosaic.shape[1], mosaic.shape[2]
    win = from_bounds(*AOI, transform).round_offsets().round_lengths()
    r0, c0 = max(int(win.row_off), 0), max(int(win.col_off), 0)
    r1 = min(r0 + int(win.height), full_h)
    c1 = min(c0 + int(win.width), full_w)
    clip = mosaic[:, r0:r1, c0:c1]
    clip_transform = rasterio.windows.transform(
        rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0), transform)
    meta.update(driver="GTiff", height=clip.shape[1], width=clip.shape[2],
                transform=clip_transform, crs="EPSG:4326", count=1,
                dtype="int16", nodata=-32768, compress="deflate", tiled=True)
    with rasterio.open(C.DEM_RAW, "w", **meta) as dst:
        dst.write(clip[0], 1)
    log(f"DEM saved: {C.DEM_RAW} ({clip.shape[2]}x{clip.shape[1]} px, EPSG:4326)")


def reproject_dem() -> None:
    if os.path.exists(C.DEM):
        log(f"analysis grid cached: {C.DEM}")
        return
    with rasterio.open(C.DEM_RAW) as src:
        transform, width, height = calculate_default_transform(
            src.crs, C.TARGET_CRS, src.width, src.height, *src.bounds,
            resolution=C.TARGET_RES)
        dst = np.full((height, width), np.nan, dtype="float32")
        reproject(source=rasterio.band(src, 1), destination=dst,
                  src_transform=src.transform, src_crs=src.crs,
                  dst_transform=transform, dst_crs=C.TARGET_CRS,
                  src_nodata=src.nodata, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
        prof = src.profile.copy()
    prof.update(crs=C.TARGET_CRS, transform=transform, width=width,
                height=height, dtype="float32", nodata=NODATA, count=1)
    write_raster(C.DEM, dst, prof)
    finite = dst[np.isfinite(dst)]
    log(f"analysis grid: {C.DEM} ({width}x{height} @ {C.TARGET_RES} m, "
        f"{C.TARGET_CRS}); elevation {finite.min():.0f}..{finite.max():.0f} m")


# --------------------------------------------------------------------------- #
# 2. Sentinel-1 RTC gamma-0 -> analysis grid (per date, per polarisation)
# --------------------------------------------------------------------------- #
def _rtc_items(date: str) -> list:
    """RTC items over the AOI on `date` for the configured relative orbit."""
    dt = f"{date}T00:00:00Z/{date}T23:59:59Z"
    feats = mpc_search(C.MPC_STAC, C.RTC_COLLECTION, AOI, dt, limit=50)
    sel = [f for f in feats
           if f["properties"].get("sat:relative_orbit") == C.S1_RELATIVE_ORBIT
           and f["properties"].get("sat:orbit_state") == C.S1_ORBIT_STATE]
    require(sel, f"no RTC items for {date} relorb {C.S1_RELATIVE_ORBIT}")
    return sel


def _read_item_window(signed_href: str, decimate: int = 2):
    """Windowed, multilooked (average) read of the AOI from one RTC COG.
    Returns (array, transform, crs) in the item's native CRS."""
    with rasterio.open(signed_href) as src:
        aoi_src = transform_bounds("EPSG:4326", src.crs, *AOI)
        win = from_bounds(*aoi_src, transform=src.transform)
        win = win.round_offsets().round_lengths()
        # clip window to raster
        win = win.intersection(rasterio.windows.Window(0, 0, src.width, src.height))
        out_h = max(int(win.height) // decimate, 1)
        out_w = max(int(win.width) // decimate, 1)
        arr = src.read(1, window=win, out_shape=(out_h, out_w),
                       resampling=Resampling.average, boundless=False)
        arr = arr.astype("float32")
        arr[arr <= 0] = np.nan            # RTC nodata is 0 / -32768
        t = src.window_transform(win)
        t = t * t.scale(win.width / out_w, win.height / out_h)
        return arr, t, src.crs


def fetch_sar_date(date: str) -> None:
    need = [pol for pol in C.S1_POLARIZATIONS
            if not os.path.exists(C.sar_path(date, pol))]
    if not need:
        log(f"SAR {date}: cached ({', '.join(C.S1_POLARIZATIONS)})")
        return
    items = _rtc_items(date)
    log(f"SAR {date}: {len(items)} RTC frame(s), relorb {C.S1_RELATIVE_ORBIT}")
    for pol in need:
        tmp_paths = []
        for i, it in enumerate(items):
            href = mpc_sign(C.MPC_SIGN, it["assets"][pol]["href"])
            arr, t, crs = _read_item_window(href)
            prof = {"driver": "GTiff", "height": arr.shape[0], "width": arr.shape[1],
                    "count": 1, "dtype": "float32", "crs": crs, "transform": t,
                    "nodata": NODATA, "compress": "deflate", "tiled": True}
            tmp = os.path.join(C.PROC, f"_tmp_{date}_{pol}_{i}.tif")
            write_raster(tmp, arr, prof)
            tmp_paths.append(tmp)
        # warp each frame onto the grid, then average across frames (multilook)
        grids = []
        for j, tmp in enumerate(tmp_paths):
            gtmp = os.path.join(C.PROC, f"_grid_{date}_{pol}_{j}.tif")
            warp_to_grid(tmp, C.DEM, gtmp, resampling=Resampling.average)
            with rasterio.open(gtmp) as g:
                a = g.read(1).astype("float32")
                a[a == g.nodata] = np.nan
            grids.append(a)
        stack = np.stack(grids, axis=0)
        mosaic = np.nanmean(stack, axis=0)
        prof = rasterio.open(C.DEM).profile.copy()
        prof.update(dtype="float32", nodata=NODATA, count=1)
        write_raster(C.sar_path(date, pol), mosaic, prof)
        cov = 100 * np.mean(np.isfinite(mosaic))
        log(f"  {pol.upper()} mosaic -> {os.path.basename(C.sar_path(date, pol))} "
            f"(coverage {cov:.1f}%)")
        for p in tmp_paths:
            _rm(p)
        for j in range(len(tmp_paths)):
            _rm(os.path.join(C.PROC, f"_grid_{date}_{pol}_{j}.tif"))


def _rm(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# 3. Global Flood Database reference -> analysis grid
# --------------------------------------------------------------------------- #
def fetch_gfd() -> None:
    if not os.path.exists(C.GFD_TIF):
        import zipfile
        zpath = os.path.join(C.RAW, C.GFD_EVENT)
        if not os.path.exists(zpath):
            require(download_file(C.GFD_URL, zpath),
                    "could not download the Global Flood Database event")
        with zipfile.ZipFile(zpath) as z:
            tif = next(n for n in z.namelist() if n.lower().endswith(".tif"))
            z.extract(tif, C.RAW)
            os.replace(os.path.join(C.RAW, tif), C.GFD_TIF)
        log(f"GFD event extracted: {C.GFD_TIF}")
    else:
        log(f"GFD event cached: {C.GFD_TIF}")

    # band 1 = 'flooded' (1 = flood), band 3 = 'clear_views' (>0 = observed).
    if not os.path.exists(C.GFD_FLOOD):
        warp_to_grid(C.GFD_TIF, C.DEM, C.GFD_FLOOD,
                     resampling=Resampling.nearest, src_band=1)
        _binarise(C.GFD_FLOOD, lambda a: a >= 1)
        log(f"GFD flood reference on grid -> {C.GFD_FLOOD}")
    if not os.path.exists(C.GFD_VALID):
        warp_to_grid(C.GFD_TIF, C.DEM, C.GFD_VALID,
                     resampling=Resampling.nearest, src_band=3)
        _binarise(C.GFD_VALID, lambda a: a >= 1)
        log(f"GFD observation mask on grid -> {C.GFD_VALID}")


def _binarise(path: str, fn) -> None:
    with rasterio.open(path) as src:
        a = src.read(1)
        prof = src.profile.copy()
    out = fn(a).astype("uint8")
    prof.update(dtype="uint8", nodata=255, count=1)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(out, 1)


# --------------------------------------------------------------------------- #
# 4. JRC Global Surface Water occurrence -> analysis grid
# --------------------------------------------------------------------------- #
def fetch_jrc() -> None:
    if os.path.exists(JRC_OCCURRENCE):
        log(f"JRC occurrence cached: {JRC_OCCURRENCE}")
        return
    feats = mpc_search(C.MPC_STAC, C.JRC_COLLECTION, AOI, limit=10)
    require(feats, "no JRC Global Surface Water items over the AOI")
    tmp_paths = []
    for i, f in enumerate(feats):
        href = mpc_sign(C.MPC_SIGN, f["assets"]["occurrence"]["href"])
        with rasterio.open(href) as src:
            aoi_src = transform_bounds("EPSG:4326", src.crs, *AOI)
            win = from_bounds(*aoi_src, transform=src.transform)
            win = win.round_offsets().round_lengths().intersection(
                rasterio.windows.Window(0, 0, src.width, src.height))
            if win.width < 1 or win.height < 1:
                continue
            a = src.read(1, window=win).astype("float32")
            t = src.window_transform(win)
            prof = {"driver": "GTiff", "height": a.shape[0], "width": a.shape[1],
                    "count": 1, "dtype": "float32", "crs": src.crs,
                    "transform": t, "nodata": NODATA, "compress": "deflate",
                    "tiled": True}
        tmp = os.path.join(C.PROC, f"_jrc_{i}.tif")
        write_raster(tmp, a, prof)
        tmp_paths.append(tmp)
    require(tmp_paths, "JRC occurrence window empty over the AOI")
    grids = []
    for j, tmp in enumerate(tmp_paths):
        gt = os.path.join(C.PROC, f"_jrcg_{j}.tif")
        warp_to_grid(tmp, C.DEM, gt, resampling=Resampling.average)
        with rasterio.open(gt) as g:
            arr = g.read(1).astype("float32")
            arr[arr == g.nodata] = np.nan
        grids.append(arr)
        _rm(tmp)
        _rm(gt)
    # Tiles that miss the AOI are all-NaN; nanmax over the stack keeps the covered
    # tile's value (all-NaN columns stay NaN — expected, so silence the warning).
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        occ = np.nanmax(np.stack(grids, axis=0), axis=0)   # occurrence 0..100 %
    prof = rasterio.open(C.DEM).profile.copy()
    prof.update(dtype="float32", nodata=NODATA, count=1)
    write_raster(JRC_OCCURRENCE, occ, prof)
    log(f"JRC occurrence on grid -> {JRC_OCCURRENCE}")


def main() -> int:
    step_header("01 — acquire DEM, Sentinel-1 RTC, GFD reference, JRC water")
    fetch_dem()
    require(os.path.exists(C.DEM_RAW), "DEM is required and could not be obtained")
    reproject_dem()
    for date in (C.PRE_DATE, C.DURING_DATE):
        fetch_sar_date(date)
    fetch_gfd()
    fetch_jrc()
    return 0


if __name__ == "__main__":
    sys.exit(main())
