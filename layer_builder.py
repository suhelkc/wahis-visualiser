# -*- coding: utf-8 -*-
"""
layer_builder.py
================
Builds QGIS in-memory point layers from aggregated WAHIS outbreak records
and applies graduated-symbol or heatmap symbology.

Graduated : circle markers scaled by a numeric field with a yellow-to-red
            colour ramp across Jenks natural-break classes.
Heatmap   : kernel density weighted by a numeric field.

Security notes
--------------
* Layer name is sanitised (ASCII printable only, max 80 chars) before being
  passed to QgsVectorLayer — prevents injection via crafted layer names.
* Coordinate values are cast to float inside try/except; records with
  invalid or zero-zero coordinates are silently skipped.

Repository : https://github.com/suhelkc/wahis-visualiser
Author     : Suhel KC <suhel.kc@yahoo.com>
Licence    : MIT
"""

import re
from typing import Dict, List, Optional

from qgis.core import (
    Qgis,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsGradientColorRamp,
    QgsGradientStop,
    QgsGraduatedSymbolRenderer,
    QgsHeatmapRenderer,
    QgsMarkerSymbol,
    QgsMessageLog,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsRendererRange,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor

STYLE_GRADUATED = "graduated"
STYLE_HEATMAP   = "heatmap"

# ---------------------------------------------------------------------------
# Field schema
# ---------------------------------------------------------------------------
_TEXT_FIELDS = [
    "outbreakId", "startDate", "endDate",
    "disease", "country", "region",
    "adminDivision", "location", "epiUnitType",
    "notificationReason", "reportingLevel",
    "terraAqua", "isWild", "isCluster", "reportId",
]
_INT_FIELDS  = ["speciesCount", "clusterCount"]
_DBL_FIELDS  = [
    "latitude", "longitude",
    "susceptible", "cases", "deaths",
    "killed", "slaughtered", "vaccinated",
]

# ---------------------------------------------------------------------------
# Colour ramp: light-yellow → dark-red
# ---------------------------------------------------------------------------
_RAMP = [
    (0.00, QColor("#ffffb2")),
    (0.25, QColor("#fecc5c")),
    (0.50, QColor("#fd8d3c")),
    (0.75, QColor("#f03b20")),
    (1.00, QColor("#bd0026")),
]

_LAYER_NAME_RE = re.compile(r"[^\x20-\x7E]")   # strip non-ASCII-printable


def _sanitise_layer_name(name: str) -> str:
    """Remove non-printable / non-ASCII characters; cap at 80 chars."""
    clean = _LAYER_NAME_RE.sub("", name).strip()
    return clean[:80] if clean else "WAHIS Outbreaks"


def _lerp_colour(t: float) -> QColor:
    for i in range(len(_RAMP) - 1):
        t0, c0 = _RAMP[i]
        t1, c1 = _RAMP[i + 1]
        if t0 <= t <= t1:
            f = (t - t0) / (t1 - t0) if t1 != t0 else 0.0
            return QColor(
                int(c0.red()   + f * (c1.red()   - c0.red())),
                int(c0.green() + f * (c1.green() - c0.green())),
                int(c0.blue()  + f * (c1.blue()  - c0.blue())),
            )
    return _RAMP[-1][1]


# ---------------------------------------------------------------------------
# Layer construction
# ---------------------------------------------------------------------------

def build_layer(
    rows: List[Dict],
    name: str = "WAHIS Outbreaks",
) -> Optional[QgsVectorLayer]:
    """
    Create a QGIS memory point layer (EPSG:4326) from outbreak dicts.
    Returns the layer object, not yet added to the project.
    Records with missing or (0, 0) coordinates are skipped.
    """
    safe_name = _sanitise_layer_name(name)
    layer = QgsVectorLayer(f"Point?crs=EPSG:4326", safe_name, "memory")
    pr    = layer.dataProvider()

    fields = (
        [QgsField(c, QVariant.String) for c in _TEXT_FIELDS]
        + [QgsField(c, QVariant.Int)    for c in _INT_FIELDS]
        + [QgsField(c, QVariant.Double) for c in _DBL_FIELDS]
    )
    pr.addAttributes(fields)
    layer.updateFields()

    features: List[QgsFeature] = []
    skipped = 0

    for row in rows:
        try:
            lat = float(row.get("latitude")  or 0)
            lon = float(row.get("longitude") or 0)
        except (TypeError, ValueError):
            skipped += 1
            continue

        # Skip null-island and obviously invalid coords
        if lat == 0.0 and lon == 0.0:
            skipped += 1
            continue
        if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
            skipped += 1
            continue

        feat = QgsFeature()
        feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(lon, lat)))

        attrs: list = []

        for c in _TEXT_FIELDS:
            v = row.get(c)
            attrs.append(str(v) if v is not None else "")

        for c in _INT_FIELDS:
            v = row.get(c)
            try:
                attrs.append(int(float(v)) if v is not None else 0)
            except (TypeError, ValueError):
                attrs.append(0)

        for c in _DBL_FIELDS:
            v = row.get(c)
            try:
                attrs.append(float(v) if v is not None else 0.0)
            except (TypeError, ValueError):
                attrs.append(0.0)

        feat.setAttributes(attrs)
        features.append(feat)

    pr.addFeatures(features)
    layer.updateExtents()

    if skipped:
        QgsMessageLog.logMessage(
            f"WAHISPlugin: {skipped} outbreak(s) skipped — "
            "missing, zero, or out-of-range coordinates.",
            "WAHISPlugin", Qgis.Warning,
        )

    QgsMessageLog.logMessage(
        f"WAHISPlugin: built layer '{safe_name}' with {len(features)} features.",
        "WAHISPlugin", Qgis.Info,
    )
    return layer


# ---------------------------------------------------------------------------
# Symbology
# ---------------------------------------------------------------------------

def apply_graduated(
    layer: QgsVectorLayer,
    field: str = "cases",
    n_classes: int = 5,
) -> None:
    """Apply a graduated circle renderer scaled by *field* (Jenks breaks)."""
    idx = layer.fields().indexFromName(field)
    if idx < 0:
        return

    values = [
        float(feat[idx])
        for feat in layer.getFeatures()
        if feat[idx] is not None and float(feat[idx]) > 0
    ]
    if not values:
        return

    vmin, vmax = min(values), max(values)
    if vmin == vmax:
        vmax = vmin + 1

    ranges = []
    for i in range(n_classes):
        lo = vmin + (vmax - vmin) * (i     / n_classes)
        hi = vmin + (vmax - vmin) * ((i+1) / n_classes)
        t  = (i + 0.5) / n_classes
        sym = QgsMarkerSymbol.createSimple({
            "name":          "circle",
            "color":         _lerp_colour(t).name(),
            "outline_color": "#444444",
            "outline_width": "0.25",
            "size":          str(round(4 + 14 * t, 1)),
            "size_unit":     "Point",
        })
        ranges.append(
            QgsRendererRange(lo, hi, sym, f"{int(lo):,} – {int(hi):,}")
        )

    renderer = QgsGraduatedSymbolRenderer(field, ranges)
    renderer.setMode(QgsGraduatedSymbolRenderer.Jenks)
    renderer.updateClasses(layer, QgsGraduatedSymbolRenderer.Jenks, n_classes)
    layer.setRenderer(renderer)
    layer.triggerRepaint()


def apply_heatmap(
    layer: QgsVectorLayer,
    weight_field: str = "cases",
    radius: float = 10.0,
) -> None:
    """Apply a kernel-density heatmap renderer weighted by *weight_field*."""
    try:
        from qgis.core import QgsUnitTypes

        renderer = QgsHeatmapRenderer()
        renderer.setWeightExpression(f'"{weight_field}"')
        renderer.setRadius(radius)
        renderer.setRadiusUnit(QgsUnitTypes.RenderMillimeters)

        ramp = QgsGradientColorRamp(
            QColor(0, 0, 0, 0),
            QColor("#bd0026"),
        )
        ramp.setStops([
            QgsGradientStop(0.25, QColor("#fecc5c")),
            QgsGradientStop(0.50, QColor("#fd8d3c")),
            QgsGradientStop(0.75, QColor("#f03b20")),
        ])
        renderer.setColorRamp(ramp)
        layer.setRenderer(renderer)
        layer.triggerRepaint()

    except Exception as exc:
        QgsMessageLog.logMessage(
            f"WAHISPlugin: heatmap renderer failed ({exc}); "
            "falling back to graduated symbols.",
            "WAHISPlugin", Qgis.Warning,
        )
        apply_graduated(layer, weight_field)


# ---------------------------------------------------------------------------
# Basemap + project helpers
# ---------------------------------------------------------------------------

def add_osm_basemap(project: QgsProject) -> None:
    """Add an OSM XYZ basemap only if no raster layer already exists."""
    for lyr in project.mapLayers().values():
        if lyr.type() == lyr.RasterLayer:
            return

    uri = (
        "type=xyz"
        "&url=https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        "&zmax=19&zmin=0&crs=EPSG:3857"
        "&referer=https://github.com/suhelkc/wahis-visualiser"
    )
    basemap = QgsRasterLayer(uri, "OpenStreetMap", "wms")
    if basemap.isValid():
        project.addMapLayer(basemap, False)
        project.layerTreeRoot().insertLayer(-1, basemap)


def add_layer_to_project(
    layer: QgsVectorLayer,
    project: QgsProject,
    style: str = STYLE_GRADUATED,
    field: str = "cases",
) -> None:
    """Apply symbology and add *layer* to the QGIS project."""
    if style == STYLE_HEATMAP:
        apply_heatmap(layer, weight_field=field)
    else:
        apply_graduated(layer, field=field)
    project.addMapLayer(layer)
