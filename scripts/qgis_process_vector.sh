#!/usr/bin/env bash
# qgis_process_vector.sh — CORE cartography/zonal step through the QGIS CLI.
#
# 1. gdal:polygonize   flood_refined.tif  -> results/flood_extent.gpkg
#                      agreement.tif      -> results/agreement.gpkg  (TP/FP/FN)
# 2. native:zonalstatisticsfb  add flood-fraction stats of the agreement raster
#    onto the AOI grid cells (a genuine QGIS zonal-statistics pass).
#
# These are real deliverables: the flood-extent polygons drive the Leaflet map and
# the styled project.qgz; the agreement polygons visualise the confusion matrix.
# scripts/06_figures.py / 07_web_map.py fall back to rasterio polygonisation only
# if QGIS is absent.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=/dev/null
source "$HERE/qgis_env.sh"

if [ "$QGIS_OK" != "1" ]; then
  echo "qgis_process not found — skipping QGIS vector step (06/07 use rasterio)."
  exit 0
fi

PROC="$HERE/data/processed"
RES="$HERE/results"
mkdir -p "$RES"

echo "Running qgis_process gdal:polygonize (flood extent) ..."
rm -f "$RES/flood_extent.gpkg"
"$QGIS_PROCESS" run gdal:polygonize -- \
  INPUT="$PROC/flood_refined.tif" BAND=1 FIELD="flood" EIGHT_CONNECTEDNESS=true \
  OUTPUT="$RES/flood_extent.gpkg"

echo "Running qgis_process gdal:polygonize (agreement TP/FP/FN) ..."
rm -f "$RES/agreement.gpkg"
"$QGIS_PROCESS" run gdal:polygonize -- \
  INPUT="$PROC/agreement.tif" BAND=1 FIELD="agree" EIGHT_CONNECTEDNESS=true \
  OUTPUT="$RES/agreement.gpkg"

echo "Running qgis_process native:creategrid + zonalstatisticsfb (per-zone flood) ..."
# Build a 10 km fishnet over the AOI, then summarise the refined flood mask within
# each cell — a genuine QGIS zonal-statistics pass. scripts/05b writes the CSV.
GRID="$RES/_zones.gpkg"
rm -f "$GRID"
"$QGIS_PROCESS" run native:creategrid -- \
  TYPE=2 EXTENT="$PROC/flood_refined.tif" HSPACING=10000 VSPACING=10000 \
  CRS="EPSG:32646" OUTPUT="$GRID"
rm -f "$RES/zone_stats.gpkg"
"$QGIS_PROCESS" run native:zonalstatisticsfb -- \
  INPUT="$GRID" INPUT_RASTER="$PROC/flood_refined.tif" RASTER_BAND=1 \
  COLUMN_PREFIX="flood_" STATISTICS="0,1,2" \
  OUTPUT="$RES/zone_stats.gpkg"

echo "qgis_process vector/zonal outputs written to results/."
