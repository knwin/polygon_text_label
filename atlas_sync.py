# -*- coding: utf-8 -*-
"""Dynamic Atlas geometry-to-layout projection helper."""

from typing import Optional

from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtGui import QPolygonF
from qgis.core import (
    QgsCoordinateTransform,
    QgsGeometry,
    QgsLayoutItemMap,
    QgsPointXY,
    QgsWkbTypes,
)


def project_atlas_feature_to_layout(
    layout,
    linked_map: Optional[QgsLayoutItemMap],
    simplify_tolerance_mm: float = 0.5,
    clip_to_map: bool = True,
) -> Optional[QPolygonF]:
    """Project the active Atlas feature's largest polygon ring to layout scene mm.

    Returns a QPolygonF in layout scene coordinates (without a duplicate closing
    vertex), or None if no valid polygon feature is available.
    """
    if layout is None or linked_map is None:
        return None

    report_ctx = layout.reportContext()
    if report_ctx is None:
        return None

    feature = report_ctx.feature()
    if not feature.isValid() or not feature.hasGeometry():
        return None

    layer = report_ctx.layer()
    if layer is None:
        atlas = layout.atlas()
        if atlas is not None:
            layer = atlas.coverageLayer()

    geom = QgsGeometry(feature.geometry())
    if geom.isEmpty():
        return None

    if QgsWkbTypes.geometryType(geom.wkbType()) != QgsWkbTypes.PolygonGeometry:
        return None

    # Transform coverage layer CRS -> linked map CRS
    map_crs = linked_map.crs()
    if layer is not None and layer.crs().isValid() and map_crs.isValid():
        if layer.crs() != map_crs:
            xform = QgsCoordinateTransform(
                layer.crs(), map_crs, layout.project()
            )
            geom.transform(xform)

    if geom.isEmpty():
        return None

    # Optional clip to map extent so off-map geometry doesn't overshoot the page
    if clip_to_map:
        extent_geom = QgsGeometry.fromRect(linked_map.extent())
        geom = geom.intersection(extent_geom)
        if geom.isEmpty():
            return None

    # Extract largest polygon ring (by area) for QgsLayoutItemPolygon
    largest_ring = _extract_largest_exterior_ring(geom)
    if not largest_ring or len(largest_ring) < 3:
        return None

    # Convert map coordinates -> linked map item coordinates -> layout scene mm
    scene_pts = []
    for pt in largest_ring:
        item_pt = linked_map.mapToItemCoords(QPointF(pt.x(), pt.y()))
        scene_pt = linked_map.mapToScene(item_pt)
        scene_pts.append(QgsPointXY(scene_pt.x(), scene_pt.y()))

    if len(scene_pts) < 3:
        return None

    # Close ring for QgsGeometry simplification in layout mm space
    if scene_pts[0] != scene_pts[-1]:
        scene_pts.append(scene_pts[0])

    layout_geom = QgsGeometry.fromPolygonXY([scene_pts])
    if simplify_tolerance_mm > 0.0 and not layout_geom.isEmpty():
        simplified = layout_geom.simplify(float(simplify_tolerance_mm))
        if not simplified.isEmpty():
            layout_geom = simplified

    poly = layout_geom.asPolygon()
    if not poly or len(poly[0]) < 3:
        return None

    ring = poly[0]
    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring = ring[:-1]
    if len(ring) < 3:
        return None

    return QPolygonF([QPointF(pt.x(), pt.y()) for pt in ring])


def _extract_largest_exterior_ring(geom: QgsGeometry):
    """Return the exterior ring of the largest polygon part in geom."""
    if geom.isMultipart():
        multi = geom.asMultiPolygon()
        best_ring = None
        best_area = -1.0
        for poly in multi:
            if not poly or len(poly[0]) < 3:
                continue
            part_geom = QgsGeometry.fromPolygonXY(poly)
            area = part_geom.area()
            if area > best_area:
                best_area = area
                best_ring = poly[0]
        return best_ring

    if QgsWkbTypes.geometryType(geom.wkbType()) == QgsWkbTypes.PolygonGeometry:
        poly = geom.asPolygon()
        if poly and len(poly[0]) >= 3:
            return poly[0]

    # GeometryCollection (e.g., from clipping): pick largest polygon member
    best_ring = None
    best_area = -1.0
    for part in geom.asGeometryCollection():
        if QgsWkbTypes.geometryType(part.wkbType()) == QgsWkbTypes.PolygonGeometry:
            ring = _extract_largest_exterior_ring(part)
            if ring:
                area = part.area()
                if area > best_area:
                    best_area = area
                    best_ring = ring
    return best_ring
