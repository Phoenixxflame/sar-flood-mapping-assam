#!/usr/bin/env python3
"""
08_qgis_project.py — build a styled QGIS project (project.qgz) with PyQGIS.

Run with QGIS's own Python (see qgis_env.sh / run_all.sh). Adds, all styled:
  * during-flood VV gamma-0 (dB-stretched greyscale) as the base SAR image
  * the SAR-vs-GFD agreement raster (TP/FP/FN paletted)
  * the SAR flood-only extent polygons (gdal:polygonize output)
  * the Global Flood Database reference extent (paletted)
then saves project.qgz in EPSG:32646.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402

from qgis.core import (  # noqa: E402
    QgsApplication, QgsProject, QgsRasterLayer, QgsVectorLayer,
    QgsCoordinateReferenceSystem, QgsContrastEnhancement,
    QgsSingleBandGrayRenderer, QgsPalettedRasterRenderer,
    QgsSimpleFillSymbolLayer, QgsFillSymbol,
)
from qgis.PyQt.QtGui import QColor  # noqa: E402


def add_sar(project, layers):
    if not os.path.exists(C.sar_path(C.DURING_DATE, C.PRIMARY_POL)):
        return
    rl = QgsRasterLayer(C.sar_path(C.DURING_DATE, C.PRIMARY_POL),
                        f"Sentinel-1 VV γ⁰ during-flood ({C.DURING_DATE})")
    if not rl.isValid():
        return
    prov = rl.dataProvider()
    ren = QgsSingleBandGrayRenderer(prov, 1)
    ce = QgsContrastEnhancement(prov.dataType(1))
    ce.setContrastEnhancementAlgorithm(
        QgsContrastEnhancement.StretchToMinimumMaximum)
    ce.setMinimumValue(0.01)      # linear power stretch (~ -20 dB .. -3 dB)
    ce.setMaximumValue(0.5)
    ren.setContrastEnhancement(ce)
    rl.setRenderer(ren)
    project.addMapLayer(rl)
    layers.append("SAR VV during")


def add_agreement(project, layers):
    if not os.path.exists(C.AGREEMENT):
        return
    rl = QgsRasterLayer(C.AGREEMENT, "Agreement vs GFD (TP/FP/FN)")
    if not rl.isValid():
        return
    classes = [QgsPalettedRasterRenderer.Class(
        k, QColor(C.AGREE_COLORS[k]), C.AGREE_NAMES[k]) for k in (1, 2, 3)]
    rl.setRenderer(QgsPalettedRasterRenderer(rl.dataProvider(), 1, classes))
    rl.setOpacity(0.75)
    project.addMapLayer(rl)
    layers.append("agreement")


def add_gfd(project, layers):
    if not os.path.exists(C.GFD_FLOOD):
        return
    rl = QgsRasterLayer(C.GFD_FLOOD, "Reference flood — GFD (MODIS)")
    if not rl.isValid():
        return
    classes = [QgsPalettedRasterRenderer.Class(1, QColor(C.REF_COLOR), "flooded")]
    rl.setRenderer(QgsPalettedRasterRenderer(rl.dataProvider(), 1, classes))
    rl.setOpacity(0.5)
    project.addMapLayer(rl)
    layers.append("GFD reference")


def add_flood_polys(project, layers):
    gpkg = C.FLOOD_EXTENT_GPKG
    if not os.path.exists(gpkg):
        return
    vl = QgsVectorLayer(f"{gpkg}|subset=\"flood\"=1",
                        "SAR flood extent (refined)", "ogr")
    if not vl.isValid():
        vl = QgsVectorLayer(gpkg, "SAR flood extent (refined)", "ogr")
    if not vl.isValid():
        return
    fill = QgsSimpleFillSymbolLayer.create(
        {"color": "43,127,184,120", "outline_color": C.FLOOD_COLOR,
         "outline_width": "0.2"})
    sym = QgsFillSymbol()
    sym.changeSymbolLayer(0, fill)
    vl.renderer().setSymbol(sym)
    project.addMapLayer(vl)
    layers.append("flood polygons")


def main() -> int:
    print("\n=== 08 — styled QGIS project (PyQGIS) ===", flush=True)
    prefix = os.environ.get("QGIS_PREFIX_PATH", "/usr")
    QgsApplication.setPrefixPath(prefix, True)
    qgs = QgsApplication([], False)
    qgs.initQgis()

    project = QgsProject.instance()
    project.setCrs(QgsCoordinateReferenceSystem(C.TARGET_CRS))
    layers = []
    add_flood_polys(project, layers)
    add_agreement(project, layers)
    add_gfd(project, layers)
    add_sar(project, layers)

    out = os.path.join(C.ROOT, "project.qgz")
    ok = project.write(out)
    qgs.exitQgis()
    if not ok or not os.path.exists(out):
        print(f"ERROR: failed to write {out}", file=sys.stderr)
        return 1
    print(f"  project.qgz written -> {out}", flush=True)
    print(f"  styled layers: {', '.join(layers)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
