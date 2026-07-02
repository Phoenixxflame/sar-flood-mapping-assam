#!/usr/bin/env bash
# qgis_process_terrain.sh — CORE pipeline step run through the QGIS CLI.
#
# Derive terrain SLOPE from the UTM DEM with qgis_process:
#   gdal:slope -> data/processed/slope.tif   (degrees)
#
# This is a genuine, load-bearing input to the flood REFINE step (04): steep
# slopes are masked out of the flood mask because dark SAR returns there are
# radar shadow/layover, never standing water. scripts/02_terrain.py consumes
# slope.tif when it exists and only falls back to a numpy gradient if QGIS is
# absent. (HAND has no GDAL/QGIS-native equivalent in this install — no
# SAGA/GRASS providers — so 02_terrain.py computes it with pysheds.)
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=/dev/null
source "$HERE/qgis_env.sh"

if [ "$QGIS_OK" != "1" ]; then
  echo "qgis_process not found — skipping QGIS slope step (02 uses numpy)."
  exit 0
fi

DEM="$HERE/data/processed/dem_utm.tif"
if [ ! -f "$DEM" ]; then
  echo "DEM not found ($DEM) — run scripts/01_fetch_data.py first." >&2
  exit 1
fi

echo "Running qgis_process gdal:slope ..."
"$QGIS_PROCESS" run gdal:slope -- \
  INPUT="$DEM" BAND=1 SCALE=1.0 AS_PERCENT=false COMPUTE_EDGES=true \
  ZEVENBERGEN=false \
  OUTPUT="$HERE/data/processed/slope.tif"

echo "qgis_process slope written to data/processed/slope.tif"
