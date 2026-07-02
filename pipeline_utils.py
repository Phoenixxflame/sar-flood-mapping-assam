"""
pipeline_utils.py — shared raster/vector/SAR helpers for the Sentinel-1 flood
pipeline. Deliberately small and dependency-light (rasterio + numpy + scipy).
Every helper writes single-band GeoTIFFs on the canonical analysis grid (the
processed DEM) so downstream steps can assume perfectly aligned arrays.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import from_bounds

NODATA = -9999.0


# --------------------------------------------------------------------------- #
# NumPy 2.x / pysheds compatibility (pysheds 0.5 still uses removed aliases)
# --------------------------------------------------------------------------- #
def patch_numpy_compat() -> None:
    if not hasattr(np, "in1d"):
        np.in1d = np.isin
    for old, new in (("float_", "float64"), ("int_", "int64"),
                     ("bool8", "bool_"), ("NaN", "nan"), ("Inf", "inf")):
        if not hasattr(np, old) and hasattr(np, new):
            setattr(np, old, getattr(np, new))


# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
def log(msg: str) -> None:
    print(f"  {msg}", flush=True)


def step_header(title: str) -> None:
    print(f"\n=== {title} ===", flush=True)


def require(condition: bool, message: str) -> None:
    """Hard precondition: print an actionable message and exit non-zero."""
    if not condition:
        print(f"\nERROR: {message}", file=sys.stderr, flush=True)
        sys.exit(1)


# --------------------------------------------------------------------------- #
# Raster IO
# --------------------------------------------------------------------------- #
def read_raster(path: str, band: int = 1):
    """Return (array_float32_with_nan, profile). Nodata becomes NaN."""
    with rasterio.open(path) as src:
        arr = src.read(band).astype("float32")
        prof = src.profile.copy()
        nod = src.nodata
    if nod is not None:
        arr = np.where(arr == nod, np.nan, arr)
    return arr, prof


def read_mask_raster(path: str, band: int = 1):
    """Read a 0/1 mask raster as a boolean array (nodata -> False)."""
    with rasterio.open(path) as src:
        arr = src.read(band)
        nod = src.nodata
    out = arr == 1
    if nod is not None:
        out &= arr != nod
    return out


def write_raster(path: str, arr: np.ndarray, profile: dict,
                 dtype: str = "float32", nodata: float = NODATA) -> str:
    """Write a single-band raster, replacing NaN with `nodata`."""
    out = np.array(arr, dtype=dtype)
    if np.issubdtype(out.dtype, np.floating):
        out = np.where(np.isnan(out), nodata, out)
    prof = profile.copy()
    prof.update(count=1, dtype=dtype, nodata=nodata, compress="deflate",
                tiled=True, driver="GTiff")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(out, 1)
    return path


def grid_profile(path: str) -> dict:
    """Profile of the canonical analysis grid (the processed DEM)."""
    with rasterio.open(path) as src:
        return src.profile.copy()


def dem_valid_mask(dem_path: str) -> np.ndarray:
    """Boolean mask of finite DEM cells (the modellable terrain)."""
    dem, _ = read_raster(dem_path)
    return np.isfinite(dem)


# --------------------------------------------------------------------------- #
# Reprojection / warping onto the analysis grid
# --------------------------------------------------------------------------- #
def warp_to_grid(src_path: str, grid_path: str, out_path: str,
                 resampling: Resampling = Resampling.bilinear,
                 src_band: int = 1) -> str:
    """Reproject/resample a source raster onto the exact grid of `grid_path`."""
    with rasterio.open(grid_path) as grid:
        dst_profile = grid.profile.copy()
        dst_crs = grid.crs
        dst_transform = grid.transform
        dst_w, dst_h = grid.width, grid.height

    dst = np.full((dst_h, dst_w), np.nan, dtype="float32")
    with rasterio.open(src_path) as src:
        reproject(
            source=rasterio.band(src, src_band), destination=dst,
            src_transform=src.transform, src_crs=src.crs,
            dst_transform=dst_transform, dst_crs=dst_crs,
            src_nodata=src.nodata, dst_nodata=np.nan, resampling=resampling)
    dst_profile.update(count=1, dtype="float32", nodata=NODATA)
    return write_raster(out_path, dst, dst_profile)


def windowed_fetch(remote_path: str, bounds_4326, out_path: str,
                   buffer_deg: float = 0.05, band: int = 1) -> str:
    """Read just the AOI window from a (possibly remote, /vsicurl) EPSG:4326
    raster and save it locally. bounds_4326 = (west, south, east, north)."""
    west, south, east, north = bounds_4326
    with rasterio.open(remote_path) as src:
        win = from_bounds(west - buffer_deg, south - buffer_deg,
                          east + buffer_deg, north + buffer_deg,
                          transform=src.transform)
        win = win.round_offsets().round_lengths()
        data = src.read(band, window=win)
        transform = src.window_transform(win)
        prof = src.profile.copy()
        prof.update(height=data.shape[0], width=data.shape[1], count=1,
                    transform=transform, driver="GTiff", compress="deflate",
                    tiled=True)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with rasterio.open(out_path, "w", **prof) as dst:
        dst.write(data, 1)
    return out_path


# --------------------------------------------------------------------------- #
# HTTP helpers (Microsoft Planetary Computer STAC + signing; retrying download)
# --------------------------------------------------------------------------- #
def http_json(url: str, body: dict | None = None, timeout: int = 90,
              retries: int = 4):
    """GET (body=None) or POST a JSON request, with retry/backoff."""
    for attempt in range(1, retries + 1):
        try:
            data = json.dumps(body).encode() if body is not None else None
            headers = {"User-Agent": "sar-flood-pipeline"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as exc:  # noqa: BLE001
            if attempt == retries:
                raise
            time.sleep(2 * attempt)
    return None


def download_file(url: str, dest: str, timeout: int = 300, retries: int = 4) -> bool:
    """Download a file to `dest` with retry/backoff. Follows redirects."""
    for attempt in range(1, retries + 1):
        try:
            log(f"GET {url}" + (f" (attempt {attempt})" if attempt > 1 else ""))
            req = urllib.request.Request(url, headers={"User-Agent": "sar-flood-pipeline"})
            with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"  download failed: {exc}")
            if os.path.exists(dest):
                os.remove(dest)
            if attempt < retries:
                time.sleep(2 * attempt)
    return False


def mpc_search(stac_url: str, collection: str, bbox, datetime: str | None = None,
               limit: int = 100) -> list:
    """POST a Planetary Computer STAC search and return the feature list."""
    body = {"collections": [collection], "bbox": list(bbox), "limit": limit}
    if datetime:
        body["datetime"] = datetime
    return http_json(stac_url, body).get("features", [])


def mpc_sign(sign_url: str, href: str) -> str:
    """Sign a Planetary Computer asset href (anonymous, key-free)."""
    return http_json(sign_url + urllib.parse.quote(href, safe=""))["href"]


# --------------------------------------------------------------------------- #
# SAR helpers
# --------------------------------------------------------------------------- #
def to_db(power: np.ndarray) -> np.ndarray:
    """Linear gamma-0 power -> decibels (10*log10). Non-positive -> NaN."""
    out = np.full(power.shape, np.nan, dtype="float32")
    valid = np.isfinite(power) & (power > 0)
    out[valid] = 10.0 * np.log10(power[valid])
    return out


def enhanced_lee(img: np.ndarray, size: int = 7, looks: float = 9.0) -> np.ndarray:
    """Enhanced-Lee speckle filter on a (dB) image, NaN-aware.

    Adaptive: smooths homogeneous areas, preserves edges/point targets. Uses the
    local coefficient of variation vs the theoretical speckle Cu = 1/sqrt(looks).
    """
    from scipy.ndimage import uniform_filter
    a = img.astype("float32")
    valid = np.isfinite(a).astype("float32")
    filled = np.where(np.isfinite(a), a, 0.0)

    def local(x):
        s = uniform_filter(x * valid, size=size, mode="nearest")
        n = uniform_filter(valid, size=size, mode="nearest")
        return np.where(n > 0, s / np.maximum(n, 1e-6), np.nan)

    mean = local(filled)
    mean_sq = local(filled * filled)
    var = np.maximum(mean_sq - mean * mean, 0.0)
    cu = 1.0 / np.sqrt(looks)                       # speckle coeff. of variation
    cmax = np.sqrt(1.0 + 2.0 / looks)
    ci = np.sqrt(var) / np.maximum(np.abs(mean), 1e-6)   # local CoV

    w = np.exp(-(ci - cu) / np.maximum(cmax - ci, 1e-6))
    w = np.clip(w, 0.0, 1.0)
    out = mean + w * (a - mean)
    # homogeneous -> mean; heterogeneous (ci>=cmax) -> keep original
    out = np.where(ci <= cu, mean, out)
    out = np.where(ci >= cmax, a, out)
    out[~np.isfinite(a)] = np.nan
    return out.astype("float32")


def otsu_threshold(values: np.ndarray, bins: int = 256,
                   vmin: float | None = None, vmax: float | None = None) -> float:
    """Otsu's threshold on 1-D finite values (maximises between-class variance)."""
    v = values[np.isfinite(values)]
    if vmin is not None or vmax is not None:
        lo = -np.inf if vmin is None else vmin
        hi = np.inf if vmax is None else vmax
        v = v[(v >= lo) & (v <= hi)]
    require(v.size > 0, "otsu_threshold: no finite values")
    hist, edges = np.histogram(v, bins=bins)
    hist = hist.astype("float64")
    centers = (edges[:-1] + edges[1:]) / 2.0
    w = np.cumsum(hist)
    total = w[-1]
    wb = w
    wf = total - w
    cum = np.cumsum(hist * centers)
    mb = np.where(wb > 0, cum / np.maximum(wb, 1e-12), 0.0)
    mf = np.where(wf > 0, (cum[-1] - cum) / np.maximum(wf, 1e-12), 0.0)
    between = wb * wf * (mb - mf) ** 2
    idx = int(np.argmax(between[:-1]))          # last bin has wf=0
    return float(centers[idx])


# --------------------------------------------------------------------------- #
# Confusion / overlap metrics for two boolean masks over a validity mask
# --------------------------------------------------------------------------- #
def binary_metrics(pred: np.ndarray, ref: np.ndarray, valid: np.ndarray) -> dict:
    """IoU / F1 / overall accuracy / precision / recall for pred vs ref (bool)."""
    p = pred & valid
    r = ref & valid
    tp = int(np.sum(p & r))
    fp = int(np.sum(p & ~r))
    fn = int(np.sum(~p & r))
    tn = int(np.sum(~p & ~r & valid))
    n = tp + fp + fn + tn
    iou = tp / (tp + fp + fn) if (tp + fp + fn) else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    oa = (tp + tn) / n if n else 0.0
    # Cohen's kappa
    pe = (((tp + fp) * (tp + fn) + (fn + tn) * (fp + tn)) / (n * n)) if n else 0.0
    kappa = (oa - pe) / (1 - pe) if (1 - pe) else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "iou": round(iou, 4), "f1": round(f1, 4),
            "precision": round(prec, 4), "recall": round(rec, 4),
            "overall_accuracy": round(oa, 4), "kappa": round(kappa, 4)}
