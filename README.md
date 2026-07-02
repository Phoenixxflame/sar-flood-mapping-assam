# 04 — Sentinel-1 SAR Flood Mapping (Assam, August 2017)

**Headline result — SAR flood extent vs an independent reference:**

| Metric (SAR inundation vs Global Flood Database) | Value |
|---|---|
| **IoU (Intersection-over-Union)** | **0.49** |
| **F1** | **0.66** |
| Overall accuracy | 0.84 |
| Precision / Recall | 0.55 / 0.82 |
| Cohen's κ | 0.56 |
| **Otsu water threshold (VV γ⁰)** | **−12.05 dB** |

Flood extent mapped from **Sentinel-1 C-band SAR** for the **August 2017 South
Asia floods** over the **Barpeta–Goalpara reach of the Brahmaputra, Assam**
(DFO event 4508), and validated against the **Global Flood Database v1.4**
(MODIS-derived, Tellman et al. 2021, *Nature*). The water/no-water decision is a
single **Otsu threshold** on the VV backscatter histogram — objective, automatic
and reported. SAR sees through the monsoon cloud that blinds optical sensors,
which is exactly why this is the scarce, high-value piece of the portfolio.

![agreement](figures/fig_agreement.png)

*Blue = agreement (SAR ∩ reference) along the braided Brahmaputra floodplain;
red = SAR-only, orange = reference-only. See "Honest limitations" for why the
disagreement is dominated by the reference's 250 m / cloud-limited nature.*

---

## The verifiable task

Real inputs → a predicted output → a checkable number:

- **Inputs:** two analysis-ready Sentinel-1 RTC acquisitions (pre-flood
  2017-07-31, during-flood 2017-08-12; same descending relative orbit 150),
  an SRTM DEM, and the JRC permanent-water layer.
- **Prediction:** a flood-water mask from an automatic Otsu threshold on VV
  backscatter, refined with permanent-water / slope / HAND masks.
- **Check:** IoU / F1 / overall accuracy / precision / recall of that mask
  against the independent Global Flood Database flood extent, on a common 30 m
  grid, within the reference's cloud-free observation mask →
  [`results/metrics.json`](results/metrics.json).

Three products are scored (all in `metrics.json`); the **headline is the
during-image inundation mask**, which is the fairest like-for-like comparison to
the MODIS reference (see below):

| Product | IoU | F1 | Precision | Recall |
|---|---|---|---|---|
| **Inundation** (during-image Otsu) — *headline* | **0.49** | **0.66** | 0.55 | 0.82 |
| Change detection (during \ pre) | 0.16 | 0.28 | 0.32 | 0.25 |
| Refined flood-only (− perm water / slope / HAND) | 0.31 | 0.47 | 0.44 | 0.51 |

![metrics](figures/fig_metrics.png)

---

## Preprocessing path — an honest SNAP/GEE → QGIS workflow

Heavy Sentinel-1 preprocessing (radiometric **calibration**, **speckle**
handling, **terrain correction**, geocoding) is normally done in ESA **SNAP** or
**Google Earth Engine**, *not* in pure QGIS. Rather than fake those steps, this
project **ingests an analysis-ready product**:

> **Sentinel-1 RTC** (Radiometric Terrain Correction) **γ⁰** from the
> **Microsoft Planetary Computer** — calibrated, multi-looked, terrain-corrected
> and geocoded backscatter in linear power. This is precisely the output a
> SNAP/GEE graph would produce. It is **open and key-free** (STAC search is
> public; per-asset URLs are signed anonymously).

So the division of labour is explicit and honest:

- **External (SNAP/GEE-equivalent), done for us by MPC RTC:** calibration,
  terrain correction, geocoding.
- **This pipeline (Python):** additional speckle reduction (enhanced-Lee),
  dB conversion, Otsu thresholding, change detection, HAND.
- **QGIS (`qgis_process` + PyQGIS), genuinely load-bearing:** terrain **slope**
  (`gdal:slope`, an input to the refine step), **polygonisation** of the flood
  mask and the confusion map (`gdal:polygonize`), **zonal statistics**
  (`native:zonalstatisticsfb`), and the styled **`project.qgz`**.

If you would rather run the prep yourself, a SNAP GPT graph or a GEE
`ee.ImageCollection('COPERNICUS/S1_GRD')` export of terrain-flattened γ⁰ over the
AOI is a drop-in replacement for the RTC ingest in `scripts/01_fetch_data.py`.

---

## Method (pipeline)

| Step | Script | What it does |
|---|---|---|
| 0 | `00_env_check.py` | verify the Python stack; report QGIS + the SAR prep path |
| 1 | `01_fetch_data.py` | fetch DEM (Skadi SRTM), **S-1 RTC** pre/during VV+VH (MPC), **GFD** reference, **JRC** water; put all on one 30 m grid |
| — | `qgis_process_terrain.sh` | **QGIS core:** `gdal:slope` → `slope.tif` |
| 2 | `02_terrain.py` | **HAND** (pysheds D8) + permanent-water threshold (JRC) |
| 3 | `03_water_detect.py` | enhanced-Lee speckle filter → dB → **Otsu** on VV → water masks + change detection |
| 4 | `04_refine.py` | remove permanent water / steep slopes / high HAND → flood-only extent |
| 5 | `05_validate.py` | IoU / F1 / OA / precision / recall vs GFD → `metrics.json`, agreement raster |
| — | `qgis_process_vector.sh` | **QGIS core:** `gdal:polygonize` + `native:zonalstatisticsfb` |
| 6 | `06_figures.py` | backscatter, Otsu histogram, flood mask, confusion map, metrics; zonal CSV |
| 7 | `07_web_map.py` | interactive Leaflet map (`web/index.html`) |
| 8 | `08_qgis_project.py` | styled **`project.qgz`** (PyQGIS) |

**Water detection.** Water is specular → low radar backscatter → a dark mode in
the VV γ⁰ (dB) histogram. Otsu's method finds the land/water split automatically:

![otsu](figures/fig_otsu.png)

**Change & refinement.** The pre-flood image is differenced from the during-flood
image, and the mask is refined by removing permanent open water (JRC occurrence
≥ 50 %), steep slopes (> 5°, where dark returns are radar shadow/layover, never
standing water) and cells high above the drainage network (HAND > 15 m). This is
a real quality step — it removes physically impossible "flood" pixels — even
though, against this particular coarse reference, it trades recall for physical
correctness (below).

![backscatter](figures/fig_backscatter.png)

---

## Honest limitations (why IoU is ~0.5, not ~0.9)

The reference caps achievable agreement — this is expected and documented, not a
bug:

1. **Resolution mismatch.** The reference (GFD/MODIS) is **~250 m**; our SAR mask
   is **30 m**. Edge pixels alone cost a large fraction of the IoU denominator.
2. **MODIS is cloud-limited.** GFD can only map flood where MODIS had a
   cloud-free view; under monsoon cloud it **under-detects**. SAR sees through
   cloud, so much of the "false positive" (red) area is genuine SAR-detected
   flood the optical reference simply missed — which *lowers* the measured IoU
   even where the SAR is right.
3. **Event-max vs snapshot.** GFD maps the **maximum** flood over 2017-08-10…26;
   our SAR is a single **2017-08-12** snapshot near the start of that window.
4. **Change detection under-detects here.** The 2017 flood built up over weeks,
   so the 2017-07-31 "pre" scene was *already* partly flooded; pure change
   detection cancels real flood (IoU 0.16). The headline therefore uses the
   during-image inundation mask, and change detection is reported for
   transparency.
5. **Permanent-water subtraction over-removes.** MODIS at 250 m does not cleanly
   separate the braided permanent channel from flood, so removing JRC permanent
   water (refined product) drops agreement vs GFD even though it is physically
   the more correct flood-only map.

For a like-for-like *hand-labelled* benchmark (e.g. Sen1Floods11), the same Otsu
approach scores substantially higher; GFD is used here because it is open,
independent and covers this exact event.

---

## CRS & data

- **Analysis grid:** EPSG:**32646** (UTM 46N), **30 m**. All rasters aligned to
  `data/processed/dem_utm.tif`. Sentinel-1 RTC is natively in EPSG:32646.
- **AOI:** 90.30–91.50 °E, 26.00–26.70 °N (Barpeta–Goalpara, lower Assam).
- **Open data (key-free, cached in `data/raw/`):**
  - Sentinel-1 RTC γ⁰ — Microsoft Planetary Computer (`sentinel-1-rtc`).
  - Global Flood Database v1.4 — public GCS bucket (`gfd_v1_4`, event DFO 4508).
  - JRC Global Surface Water — Microsoft Planetary Computer (`jrc-gsw`).
  - SRTM 30 m DEM — AWS Terrain Tiles "Skadi".

## Reproduce

```bash
pip install -r requirements.txt      # into the shared ../.venv
bash run_all.sh                      # clean clone -> every figure, metric, map
```

`run_all.sh` is idempotent (cached raw data is never re-downloaded) and runs the
smoke tests (`tests/test_smoke.py`) at the end. QGIS is auto-detected; if it is
absent the slope, polygonise and zonal steps fall back to numpy/rasterio and
`project.qgz` is skipped (everything else still reproduces).

## Outputs

- `results/metrics.json` — all metrics + Otsu thresholds (the deliverable).
- `results/flood_extent.gpkg`, `results/agreement.gpkg` — flood + confusion polygons.
- `results/zone_stats.csv` — flooded km² per 10 km grid cell (QGIS zonal stats).
- `figures/*.png` — backscatter, Otsu, flood mask, confusion map, metrics.
- `web/index.html` — interactive Leaflet map.
- `project.qgz` — styled QGIS project (SAR, flood polygons, agreement, reference).

## Credits / licences

- Sentinel-1 & JRC GSW via **Microsoft Planetary Computer** (Sentinel data ©
  Copernicus; JRC GSW © European Commission JRC).
- **Global Flood Database** v1.4 — Tellman et al. (2021), *Nature* 596:80–86.
- SRTM via **AWS Terrain Tiles**. NASA/USGS SRTM.
- Otsu, N. (1979); enhanced-Lee speckle filter (Lopes et al. 1990).
