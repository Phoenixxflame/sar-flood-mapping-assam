#!/usr/bin/env python3
"""
00_env_check.py — verify the Python geospatial stack is importable and report
whether the QGIS CLI (qgis_process) is available.

Exits non-zero with an exact install command if a REQUIRED library is missing,
so `run_all.sh` halts early instead of failing deep in the pipeline.

Note on SAR preprocessing: heavy Sentinel-1 prep (calibration, speckle,
terrain correction) is normally done in ESA SNAP or Google Earth Engine. This
pipeline instead INGESTS an analysis-ready product — Sentinel-1 RTC (Radiometric
Terrain Correction) gamma-0 from the Microsoft Planetary Computer — so no SNAP
install is required here. See the README's "Preprocessing path" section.
"""
import importlib
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pipeline_utils import step_header, log  # noqa: E402

REQUIRED = [
    "numpy", "scipy", "pandas", "rasterio", "geopandas", "rasterstats",
    "sklearn", "skimage", "matplotlib", "folium", "shapely", "pyproj", "pysheds",
]


def main() -> int:
    step_header("00 — environment check")
    missing = []
    for mod in REQUIRED:
        try:
            m = importlib.import_module(mod)
            ver = getattr(m, "__version__", "?")
            log(f"OK   {mod:<13} {ver}")
        except Exception as exc:  # noqa: BLE001
            missing.append(mod)
            log(f"MISS {mod:<13} ({exc})")

    if missing:
        pip_names = {"sklearn": "scikit-learn", "skimage": "scikit-image"}
        names = " ".join(pip_names.get(m, m) for m in missing)
        print("\nERROR: missing required libraries. Install with:\n", flush=True)
        print(f"    pip install {names}\n", flush=True)
        return 1

    step_header("SAR preprocessing path")
    log("Ingesting analysis-ready Sentinel-1 RTC gamma-0 from Microsoft Planetary")
    log("Computer (key-free). No ESA SNAP / GEE install needed — see README.")

    step_header("QGIS CLI")
    qp = shutil.which("qgis_process")
    if not qp:
        for app in ("/Applications/QGIS-final-4_0_2.app", "/Applications/QGIS.app",
                    "/Applications/QGIS-LTR.app"):
            cand = os.path.join(app, "Contents", "MacOS", "qgis_process")
            if os.path.exists(cand):
                qp = cand
                break
    if qp:
        try:
            out = subprocess.run([qp, "--version"], capture_output=True,
                                 text=True, timeout=60,
                                 env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
            ver = next((l for l in out.stdout.splitlines() if "QGIS" in l),
                       "qgis_process found")
            log(f"OK   {ver.strip()}  ({qp})")
        except Exception as exc:  # noqa: BLE001
            log(f"FOUND {qp} (version probe failed: {exc})")
    else:
        log("qgis_process NOT found — Python steps still run; slope falls back to "
            "numpy, polygonize/zonal fall back to rasterio, project.qgz is skipped.")

    log("environment OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
