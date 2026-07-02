"""
config.py — central parameters for the Sentinel-1 SAR flood-mapping pipeline
(August 2017 Brahmaputra / Assam floods, Barpeta–Goalpara reach).

Everything a reviewer might tune (study area, dates, CRS, backscatter band,
speckle window, refine thresholds, validation grid, data sources) lives here so
the numbered scripts stay declarative. All paths are absolute, derived from this
file's location, so scripts work no matter what directory they are launched from.
"""
from __future__ import annotations

import os

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "data", "raw")
PROC = os.path.join(ROOT, "data", "processed")
RESULTS = os.path.join(ROOT, "results")
FIGURES = os.path.join(ROOT, "figures")
WEB = os.path.join(ROOT, "web")

for _d in (RAW, PROC, RESULTS, FIGURES, WEB):
    os.makedirs(_d, exist_ok=True)

# --------------------------------------------------------------------------- #
# Study area — Barpeta–Goalpara reach of the Brahmaputra, lower Assam (EPSG:4326)
# A braided-channel floodplain that flooded heavily in the August 2017 South Asia
# floods (DFO event 4508). ~1.2° x 0.7° → ~120 km x 78 km.
# --------------------------------------------------------------------------- #
AOI = {"west": 90.30, "south": 26.00, "east": 91.50, "north": 26.70}
STUDY_AREA = "Barpeta–Goalpara reach, Brahmaputra valley, Assam, India"

# --------------------------------------------------------------------------- #
# CRS / analysis grid
# --------------------------------------------------------------------------- #
SOURCE_CRS = "EPSG:4326"
TARGET_CRS = "EPSG:32646"   # UTM zone 46N — projected, metres (also the native
                            # CRS of the Sentinel-1 RTC tiles over this AOI)
TARGET_RES = 30.0           # metres (analysis grid; SAR multilooked 10 m -> 30 m)

# --------------------------------------------------------------------------- #
# Flood event & Sentinel-1 acquisitions
# --------------------------------------------------------------------------- #
# The August 2017 South Asia floods. Reference flood window (from the DFO/GFD
# event id) is 2017-08-10 .. 2017-08-26. We use a same-relative-orbit Sentinel-1
# pair (descending, relative orbit 150) so pre/during look-geometry is identical
# and change detection is clean:
#   pre-flood   2017-07-31  (dry baseline, permanent water only)
#   during-flood 2017-08-12 (2 days into the mapped flood window, near peak)
PRE_DATE = "2017-07-31"
DURING_DATE = "2017-08-12"
S1_RELATIVE_ORBIT = 150
S1_ORBIT_STATE = "descending"
S1_POLARIZATIONS = ("vv", "vh")     # RTC gamma-0, linear power
PRIMARY_POL = "vv"                  # VV separates open water best in most floods

# --------------------------------------------------------------------------- #
# Open-data sources (no API key required)
# --------------------------------------------------------------------------- #
# Sentinel-1 RTC (Radiometrically Terrain-Corrected gamma-0) — Microsoft Planetary
# Computer. This is the ANALYSIS-READY backscatter that SNAP/GEE would otherwise
# produce (calibration + speckle-aware multilook + terrain correction + geocoding
# already applied). STAC search is open; per-asset hrefs are signed anonymously.
MPC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
MPC_SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign?href="
RTC_COLLECTION = "sentinel-1-rtc"
JRC_COLLECTION = "jrc-gsw"           # JRC Global Surface Water (permanent water)

# Reference flood extent (independent, for validation): Global Flood Database v1.4
# (Tellman et al. 2021, Nature) — MODIS-derived per-event flood maps, public GCS
# bucket. Event 4508 = Aug 2017 South Asia floods. The 5-band GeoTIFF carries a
# 'flooded' band (flood-only extent, permanent water excluded) that we validate
# against, plus a 'jrc_perm_water' band.
GFD_EVENT = "DFO_4508_From_20170810_to_20170826.zip"
GFD_URL = "https://storage.googleapis.com/gfd_v1_4/" + GFD_EVENT
GFD_BANDS = ("flooded", "duration", "clear_views", "clear_perc", "jrc_perm_water")

# SRTM 30 m DEM (for slope + HAND) — AWS Terrain Tiles "Skadi", public, no key.
# These two 1°x1° tiles cover the AOI (lat 26–27, lon 90–91 / 91–92).
SKADI_TILES = ["N26E090", "N26E091"]
SKADI_URL = "https://s3.amazonaws.com/elevation-tiles-prod/skadi/{row}/{tile}.hgt.gz"

# --------------------------------------------------------------------------- #
# Raw inputs (cached; never re-downloaded if present)
# --------------------------------------------------------------------------- #
DEM_RAW = os.path.join(RAW, "dem.tif")                 # SRTM 30 m, clipped (EPSG:4326)
GFD_TIF = os.path.join(RAW, "gfd_event.tif")           # GFD 5-band event raster
# Per-date, per-pol SAR mosaics on the analysis grid live in data/processed.

# --------------------------------------------------------------------------- #
# Processed rasters (all on the analysis grid, EPSG:32646 @ 30 m)
# --------------------------------------------------------------------------- #
DEM = os.path.join(PROC, "dem_utm.tif")                # canonical analysis grid
SLOPE = os.path.join(PROC, "slope.tif")                # qgis_process gdal:slope (deg)
HAND = os.path.join(PROC, "hand.tif")                  # height above nearest drainage (m)
PERM_WATER = os.path.join(PROC, "perm_water.tif")      # JRC occurrence >= threshold (0/1)
GFD_FLOOD = os.path.join(PROC, "gfd_flood.tif")        # GFD 'flooded' on grid (0/1)
GFD_VALID = os.path.join(PROC, "gfd_valid.tif")        # GFD coverage/clear mask (0/1)

def sar_path(date: str, pol: str) -> str:
    """Analysis-grid SAR gamma-0 power mosaic for a date/polarisation."""
    return os.path.join(PROC, f"s1_{date}_{pol}.tif")

WATER_PRE = os.path.join(PROC, "water_pre.tif")        # Otsu water, pre-flood (0/1)
WATER_DURING = os.path.join(PROC, "water_during.tif")  # Otsu water, during-flood (0/1)
# WATER_DURING is the HEADLINE SAR inundation mask (validated vs GFD).
FLOOD_CHANGE = os.path.join(PROC, "flood_change.tif")  # during & not pre (change det.)
FLOOD_REFINED = os.path.join(PROC, "flood_refined.tif")  # inundation - perm/slope/HAND
AGREEMENT = os.path.join(PROC, "agreement.tif")        # 1=TP 2=FP 3=FN vs reference

# --------------------------------------------------------------------------- #
# Vector / tabular / metric outputs
# --------------------------------------------------------------------------- #
FLOOD_EXTENT_GPKG = os.path.join(RESULTS, "flood_extent.gpkg")   # gdal:polygonize
AGREEMENT_GPKG = os.path.join(RESULTS, "agreement.gpkg")         # gdal:polygonize
ZONE_STATS_CSV = os.path.join(RESULTS, "zone_stats.csv")         # zonal-stats areas
METRICS_JSON = os.path.join(RESULTS, "metrics.json")

# --------------------------------------------------------------------------- #
# Water detection (Otsu) & speckle reduction
# --------------------------------------------------------------------------- #
# SAR speckle is multiplicative; we (a) multilook by averaging 10 m -> 30 m during
# the resample, then (b) apply an enhanced-Lee filter over this window on the dB
# image before thresholding. Otsu finds the land/water split on the VV dB
# histogram automatically (the threshold is reported in metrics.json).
LEE_WINDOW = 7                 # enhanced-Lee filter window (pixels, on 30 m grid)
LEE_LOOKS = 9.0                # effective looks after the 3x3 multilook (10->30 m)
DB_FLOOR = -30.0               # clamp very dark dB (calm-water / shadow) for Otsu
DB_CEIL = 5.0                  # clamp bright dB
OTSU_BINS = 256

# --------------------------------------------------------------------------- #
# Refinement (cut SAR false positives — the real quality step)
# --------------------------------------------------------------------------- #
# Flood water is shallow standing water on low, flat floodplain. Remove:
#   * permanent open water (JRC occurrence >= PERM_OCCURRENCE_PCT): not "flood".
#   * steep terrain (slope > SLOPE_MAX_DEG): dark returns there are radar shadow /
#     layover, never standing flood water.
#   * cells high above the drainage network (HAND > HAND_MAX_M): cannot be river
#     flood; removes shadow/dry-tarmac false positives on higher ground.
PERM_OCCURRENCE_PCT = 50.0     # JRC water-occurrence % above which = permanent water
SLOPE_MAX_DEG = 5.0            # flood only on gentle slopes
HAND_MAX_M = 15.0             # flood only within ~15 m above nearest drainage
HAND_ACCUM_CELLS = 500         # flow-accumulation threshold defining the drainage net

# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
# GFD 'flooded' is flood-only (permanent water already excluded), so it compares
# like-for-like with our refined flood mask. Validation is restricted to the AOI
# on the common 30 m grid. MODIS (GFD) is cloud-limited and coarse (~250 m), an
# honest ceiling on achievable IoU — documented in the README.
RANDOM_SEED = 42

# Cartography
FLOOD_COLOR = "#2c7fb8"
REF_COLOR = "#d7301f"
AGREE_COLORS = {1: "#2c7fb8", 2: "#f03b20", 3: "#feb24c"}   # TP / FP / FN
AGREE_NAMES = {1: "True positive (SAR∩ref)", 2: "False positive (SAR only)",
               3: "False negative (ref only)"}
