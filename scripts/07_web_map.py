#!/usr/bin/env python3
"""
07_web_map.py — self-contained Leaflet map (folium): the SAR flood extent and the
SAR-vs-GFD agreement (TP/FP/FN) as image overlays over OSM / satellite basemaps,
the AOI rectangle and a headline-metrics legend. Output: web/index.html.
Headless (no qgis2web plugin).
"""
import json
import os
import sys
import warnings

import numpy as np

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as C  # noqa: E402
from pipeline_utils import step_header, log, require  # noqa: E402


def _raster_png_4326(path, colormap, nodata_zero=True):
    """Reproject a small uint8 code raster to EPSG:4326 and colour -> (png, bounds).
    colormap: {code: (r,g,b,a)}."""
    import rasterio
    from rasterio.warp import calculate_default_transform, reproject, Resampling
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.image as mpimg

    with rasterio.open(path) as src:
        transform, w, h = calculate_default_transform(
            src.crs, "EPSG:4326", src.width, src.height, *src.bounds)
        dst = np.zeros((h, w), dtype="uint8")
        reproject(rasterio.band(src, 1), dst, dst_transform=transform,
                  dst_crs="EPSG:4326", src_nodata=src.nodata, dst_nodata=0,
                  resampling=Resampling.nearest)
        left, top = transform.c, transform.f
        right, bottom = left + w * transform.a, top + h * transform.e

    rgba = np.zeros((h, w, 4), dtype="uint8")
    for code, (r, g, b, a) in colormap.items():
        m = dst == code
        if m.any():
            rgba[m] = (r, g, b, a)
    png = os.path.join(C.WEB, os.path.basename(path).replace(".tif", "_overlay.png"))
    mpimg.imsave(png, rgba)
    return png, [[bottom, left], [top, right]]


def _hex_rgba(hx, a):
    return (int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16), a)


def main() -> int:
    step_header("07 — interactive web map (folium/Leaflet)")
    import folium
    require(os.path.exists(C.AGREEMENT), "run scripts/05_validate.py first")

    a = C.AOI
    center = [(a["south"] + a["north"]) / 2, (a["west"] + a["east"]) / 2]
    m = folium.Map(location=center, zoom_start=9, tiles=None)
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap").add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/"
              "World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery", name="Satellite", overlay=False).add_to(m)

    # SAR flood-only extent (refined)
    if os.path.exists(C.FLOOD_REFINED):
        png, bounds = _raster_png_4326(
            C.FLOOD_REFINED, {1: _hex_rgba(C.FLOOD_COLOR, 200)})
        folium.raster_layers.ImageOverlay(
            image=png, bounds=bounds, opacity=0.7,
            name="SAR flood extent (refined)").add_to(m)

    # agreement TP/FP/FN vs GFD
    png, bounds = _raster_png_4326(C.AGREEMENT, {
        1: _hex_rgba(C.AGREE_COLORS[1], 200),
        2: _hex_rgba(C.AGREE_COLORS[2], 200),
        3: _hex_rgba(C.AGREE_COLORS[3], 200)})
    folium.raster_layers.ImageOverlay(
        image=png, bounds=bounds, opacity=0.65,
        name="Agreement vs GFD (TP/FP/FN)", show=False).add_to(m)

    folium.Rectangle(bounds=[[a["south"], a["west"]], [a["north"], a["east"]]],
                     color="#444", weight=1.5, fill=False, name="AOI",
                     tooltip="Analysis extent").add_to(m)

    _add_legend(m)
    folium.LayerControl(collapsed=False).add_to(m)

    out = os.path.join(C.WEB, "index.html")
    m.save(out)
    require(os.path.getsize(out) > 0, "web/index.html is empty")
    log(f"web map -> {out} ({os.path.getsize(out)//1024} KB)")
    return 0


def _add_legend(m) -> None:
    import folium
    mt = json.load(open(C.METRICS_JSON)) if os.path.exists(C.METRICS_JSON) else {}
    rows = [("IoU (inundation vs GFD)", f"{mt.get('iou', 0):.3f}"),
            ("F1", f"{mt.get('f1', 0):.3f}"),
            ("Overall accuracy", f"{mt.get('overall_accuracy', 0):.3f}"),
            ("Recall", f"{mt.get('recall', 0):.3f}"),
            ("Otsu VV threshold", f"{mt.get('otsu_db_during', 0)} dB")]
    metric_rows = "".join(
        f"<tr><td style='padding-right:10px'>{k}</td>"
        f"<td style='text-align:right'><b>{v}</b></td></tr>" for k, v in rows)

    swatches = ""
    for k in (1, 2, 3):
        swatches += (
            f"<div><span style='display:inline-block;width:12px;height:12px;"
            f"background:{C.AGREE_COLORS[k]};margin-right:6px;"
            f"border:1px solid #888'></span>{C.AGREE_NAMES[k]}</div>")

    html = f"""
    <div style="position: fixed; bottom: 24px; left: 24px; z-index: 9999;
        background: white; padding: 12px 14px; border: 1px solid #999;
        border-radius: 6px; font: 13px/1.4 system-ui, sans-serif;
        box-shadow: 0 1px 6px rgba(0,0,0,.3); max-width: 320px;">
      <div style="font-weight:700; margin-bottom:6px;">
        Sentinel-1 SAR flood extent — Assam, Aug 2017</div>
      <table>{metric_rows}</table>
      <div style="margin-top:8px; font-weight:600;">Agreement vs GFD</div>
      {swatches}
      <div style="margin-top:6px; color:#666; font-size:11px;">
        S-1 RTC γ⁰ VV · Otsu threshold · EPSG:32646 @ 30 m<br>
        Reference: Global Flood Database v1.4 (MODIS 250 m).
      </div>
    </div>"""
    m.get_root().html.add_child(folium.Element(html))


if __name__ == "__main__":
    sys.exit(main())
