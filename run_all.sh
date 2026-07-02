#!/usr/bin/env bash
# run_all.sh — reproduce every output from open data on a clean clone.
#
# Python steps run on the project venv (rasterio/scikit-image/pysheds/folium).
# Two steps go through the QGIS CLI (slope, and polygonize+zonal-stats) and one
# builds the styled project.qgz with QGIS's own Python; all three run if a QGIS
# install is found and degrade gracefully (numpy / rasterio fallbacks) if not.
#
# SAR preprocessing note: this pipeline INGESTS analysis-ready Sentinel-1 RTC
# gamma-0 (Radiometric Terrain Correction) from the Microsoft Planetary Computer,
# i.e. the SNAP/GEE-equivalent product. No ESA SNAP / GEE install is required.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

# --- activate the shared venv if present ---------------------------------- #
if [ -z "${VIRTUAL_ENV:-}" ]; then
  for v in "$HERE/.venv" "$HERE/../.venv" "$HERE/venv"; do
    if [ -f "$v/bin/activate" ]; then
      # shellcheck source=/dev/null
      source "$v/bin/activate"; break
    fi
  done
fi
PY="${PYTHON:-python}"
echo "Using Python: $($PY -c 'import sys; print(sys.executable)')"

# --- acquire data + build the analysis grid ------------------------------- #
$PY scripts/00_env_check.py
$PY scripts/01_fetch_data.py

# --- QGIS CORE step 1: terrain slope via qgis_process --------------------- #
echo ""
echo "=== QGIS core step (gdal:slope) ==="
(
  # shellcheck source=/dev/null
  source "$HERE/qgis_env.sh"
  if [ "$QGIS_OK" = "1" ]; then
    bash "$HERE/scripts/qgis_process_terrain.sh"
  else
    echo "QGIS not found — slope will be computed in numpy (step 02)."
  fi
) || echo "WARNING: QGIS slope step failed (non-fatal); step 02 falls back."

# --- terrain (HAND, permanent water), detection, refine, validate --------- #
$PY scripts/02_terrain.py
$PY scripts/03_water_detect.py
$PY scripts/04_refine.py
$PY scripts/05_validate.py

# --- QGIS CORE step 2: polygonize + zonal statistics via qgis_process ----- #
echo ""
echo "=== QGIS core step (gdal:polygonize + native:zonalstatisticsfb) ==="
(
  # shellcheck source=/dev/null
  source "$HERE/qgis_env.sh"
  if [ "$QGIS_OK" = "1" ]; then
    bash "$HERE/scripts/qgis_process_vector.sh"
  else
    echo "QGIS not found — flood polygons via rasterio fallback (step 06)."
  fi
) || echo "WARNING: QGIS vector step failed (non-fatal); step 06 falls back."

# --- figures + web map ---------------------------------------------------- #
$PY scripts/06_figures.py
$PY scripts/07_web_map.py

# --- QGIS project build: styled project.qgz (separate Python, optional) --- #
echo ""
echo "=== QGIS project build (project.qgz) ==="
(
  # shellcheck source=/dev/null
  source "$HERE/qgis_env.sh"
  if [ "$QGIS_OK" = "1" ]; then
    run_pyqgis "$HERE/scripts/08_qgis_project.py"
  else
    echo "QGIS not found — skipped project.qgz. Install QGIS (or set QGIS_APP)"
    echo "and re-run scripts/08_qgis_project.py with QGIS's Python."
  fi
) || echo "WARNING: the QGIS project step failed (non-fatal); core outputs unaffected."

# --- smoke tests ---------------------------------------------------------- #
echo ""
echo "=== smoke tests ==="
$PY tests/test_smoke.py

echo ""
echo "=== DONE — headline metrics ==="
$PY - <<'PYEOF'
import json, os
import config as C
if os.path.exists(C.METRICS_JSON):
    m = json.load(open(C.METRICS_JSON))
    print(f"  Study area              : {m['study_area']}")
    print(f"  Event                   : {m['event']}")
    print(f"  Otsu VV threshold       : {m['otsu_db_during']} dB")
    print(f"  IoU  (inundation vs GFD): {m['iou']}")
    print(f"  F1                      : {m['f1']}")
    print(f"  Overall accuracy        : {m['overall_accuracy']}")
    print(f"  Precision / Recall      : {m['precision']} / {m['recall']}")
    print(f"  Reference flood extent  : {m['reference_flood_km2']} km²")
    print(f"  SAR inundation extent   : {m['sar_inundation_km2']} km²")
PYEOF
