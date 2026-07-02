# CLAUDE.md — 04 SAR Flood Mapping (Sentinel-1)

Inherits all rules from the umbrella `../CLAUDE.md`. This file holds the specifics.

## Goal
Map **flood extent from Sentinel-1 SAR** for a documented Assam flood event (e.g.
the 2022 Brahmaputra floods) via change detection, validated against a reference
flood layer. This is the stand-out / scarce-skill piece — SAR sees through cloud,
and few contributors can do it, so it's high value in a niche.

## Verifiable result (the centrepiece)
Agreement with an independent flood reference: **IoU / overall accuracy / F1** of
the SAR-derived flood mask vs the reference extent, plus the Otsu threshold used.
Lead the README with IoU. The water/no-water decision is objective and checkable.

## Honest scope note (important)
Heavy SAR preprocessing (calibration, speckle filtering, terrain correction) is
normally done in ESA **SNAP** or **Google Earth Engine**, not pure QGIS. Be honest
about this in the README and frame the project as a **SNAP/GEE → QGIS** workflow:
preprocessing produces analysis-ready backscatter; QGIS/`qgis_process` does the
thresholding, masking, zonal stats and cartography. Prefer `snappy`/`esa-snappy`
or a small GEE export script for the prep; if neither is available, accept a
pre-processed GRD product as input and document the step.

## Study area & data (open)
- **Sentinel-1 GRD** VV/VH, one pre-flood and one during-flood acquisition over
  the study area (Copernicus / AWS / Planetary Computer).
- **Reference flood:** Global Flood Database, Dartmouth Flood Observatory, or a
  published event footprint, for validation.
- Study area, dates, paths in `config.py`.

## Method (phases — commit after each)
0. Env check (note the SNAP/GEE dependency for prep).
1. **Preprocess** SAR to analysis-ready backscatter (SNAP/GEE/snappy), or ingest a
   provided ARD product; reproject to the metric CRS.
2. **Water detection:** speckle-reduce, then Otsu thresholding on backscatter to
   classify water; difference pre vs during for flood-only extent.
3. **Refine:** mask permanent water and steep slopes (HAND/slope from a DEM) to cut
   false positives — note this, it's a real quality step.
4. **Validate** vs the reference: IoU/accuracy/F1 → `results/metrics.json`.
5. **Visualise:** flood-extent map, before/after, styled `project.qgz` (PyQGIS),
   interactive Leaflet map.
6. README (with the SNAP/GEE honesty note) + smoke tests + `run_all.sh`.

## QGIS-visible requirement
Do the thresholding/masking/zonal steps and cartography through QGIS
(`qgis_process` + PyQGIS `project.qgz`), even though prep is external.

## Base repos / search terms
"Sentinel-1 flood mapping Otsu github", "SAR flood change detection python",
"sentinelhub / snappy flood". Keep + credit any forked LICENSE.

## Definition of done
IoU/F1 vs reference reported and reproducible; flood-extent + before/after figures;
`project.qgz`; interactive map; README states the SNAP/GEE prep honestly; tests pass.
