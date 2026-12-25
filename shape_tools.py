# -*- coding: utf-8 -*-
"""Shape polygon generators and interactive Print Layout drawing/picking tools.

Compatible with both QGIS 3.4x (Qt5/Qt6) and QGIS 4.x (Qt6).
"""

import math
from typing import Callable, List, Optional, Sequence

from qgis.PyQt.QtCore import QPointF, QRectF
from qgis.PyQt.QtGui import QBrush, QColor, QPen, QPolygonF
from qgis.PyQt.QtWidgets import QGraphicsPolygonItem
from qgis.core import (
    QgsGeometry,
    QgsLayoutItemPolygon,
    QgsLayoutItemShape,
    QgsPointXY,
)
from qgis.gui import QgsLayoutView, QgsLayoutViewRubberBand, QgsLayoutViewTool

from .compat import (
    BRUSH_STYLE_SOLID,
    CURSOR_CROSS,
    CURSOR_POINTING,
    EVENT_KEY_PRESS,
    KEY_ESCAPE,
    KEY_R,
    MOD_ALT,
    MOD_SHIFT,
    MOUSE_LEFT,
    PEN_STYLE_DASH,
    SHAPE_ELLIPSE,
    SHAPE_RECTANGLE,
    SHAPE_TRIANGLE,
)


# ---------------------------------------------------------------------------
# Pure geometry generators (all return open QPolygonF in scene mm coordinates)
# ---------------------------------------------------------------------------

def make_ellipse_polygon(
    rect: QRectF, segments: int = 64, circle: bool = False
) -> QPolygonF:
    """Create a smooth ellipse (or 1:1 circle) polygon inscribed in rect."""
    r = rect.normalized()
    cx = r.center().x()
    cy = r.center().y()
    rx = r.width() * 0.5
    ry = r.height() * 0.5
    if circle:
        rad = min(rx, ry)
        rx = rad
        ry = rad
    if rx <= 1e-6 or ry <= 1e-6:
        return QPolygonF()

    n = max(12, int(segments))
    pts = []
    for i in range(n):
        angle = 2.0 * math.pi * i / n
        pts.append(QPointF(cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
    return QPolygonF(pts)


def make_regular_polygon(
    rect: QRectF, sides: int, rotation_deg: float = -90.0, keep_aspect: bool = False
) -> QPolygonF:
    """Create a regular N-gon (e.g. pentagon=5, hexagon=6) inscribed in rect."""
    r = rect.normalized()
    cx = r.center().x()
    cy = r.center().y()
    rx = r.width() * 0.5
    ry = r.height() * 0.5
    if keep_aspect:
        rad = min(rx, ry)
        rx = rad
        ry = rad
    if rx <= 1e-6 or ry <= 1e-6 or sides < 3:
        return QPolygonF()

    start_rad = math.radians(rotation_deg)
    pts = []
    for i in range(int(sides)):
        angle = start_rad + 2.0 * math.pi * i / sides
        pts.append(QPointF(cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
    return QPolygonF(pts)


def make_star_polygon(
    rect: QRectF,
    points: int = 5,
    inner_ratio: float = 0.45,
    rotation_deg: float = -90.0,
    keep_aspect: bool = False,
) -> QPolygonF:
    """Create a star polygon inscribed in rect."""
    r = rect.normalized()
    cx = r.center().x()
    cy = r.center().y()
    rx = r.width() * 0.5
    ry = r.height() * 0.5
    if keep_aspect:
        rad = min(rx, ry)
        rx = rad
        ry = rad
    if rx <= 1e-6 or ry <= 1e-6 or points < 3:
        return QPolygonF()

    ratio = max(0.15, min(0.85, float(inner_ratio)))
    start_rad = math.radians(rotation_deg)
    total_verts = int(points) * 2
    pts = []
    for i in range(total_verts):
        angle = start_rad + math.pi * i / points
        scale = 1.0 if (i % 2 == 0) else ratio
        pts.append(
            QPointF(
                cx + rx * scale * math.cos(angle),
                cy + ry * scale * math.sin(angle),
            )
        )
    return QPolygonF(pts)


def make_preset_polygon(
    shape_key: str,
    rect: QRectF,
    constrain_square: bool = False,
    rotation_offset_deg: float = 0.0,
) -> QPolygonF:
    """Dispatch preset key to the corresponding polygon generator."""
    if shape_key == "ellipse":
        return make_ellipse_polygon(rect, segments=64, circle=constrain_square)
    if shape_key == "circle":
        return make_ellipse_polygon(rect, segments=64, circle=True)
    if shape_key == "star":
        return make_star_polygon(
            rect,
            points=5,
            inner_ratio=0.45,
            rotation_deg=-90.0 + rotation_offset_deg,
            keep_aspect=constrain_square,
        )
    if shape_key == "pentagon":
        return make_regular_polygon(
            rect,
            sides=5,
            rotation_deg=-90.0 + rotation_offset_deg,
            keep_aspect=constrain_square,
        )
    if shape_key in ("hexagon", "hexagon_flat"):
        # Flat-top hexagon (0 deg): horizontal top & bottom edges.
        # Adding 30 deg (or -90 deg) yields pointy-top (vertical left & right edges).
        return make_regular_polygon(
            rect,
            sides=6,
            rotation_deg=0.0 + rotation_offset_deg,
            keep_aspect=constrain_square,
        )
    if shape_key == "hexagon_pointy":
        return make_regular_polygon(
            rect,
            sides=6,
            rotation_deg=30.0 + rotation_offset_deg,
            keep_aspect=constrain_square,
        )
    return QPolygonF()


def simplify_freehand_polygon(
    points: Sequence[QPointF], tolerance_mm: float = 0.6
) -> QPolygonF:
    """Clean and simplify a sequence of freehand trace points into a valid polygon."""
    if len(points) < 3:
        return QPolygonF()

    xy = [QgsPointXY(p.x(), p.y()) for p in points]
    if xy[0] != xy[-1]:
        xy.append(xy[0])

    geom = QgsGeometry.fromPolygonXY([xy])
    if geom.isEmpty():
        return QPolygonF()

    if not geom.isGeosValid():
        geom = geom.makeValid()
        if geom.isEmpty():
            return QPolygonF()

    if tolerance_mm > 0.0:
        simplified = geom.simplify(float(tolerance_mm))
        if not simplified.isEmpty():
            geom = simplified

    # Extract largest polygon ring if makeValid split self-intersections
    ring = None
    if geom.isMultipart():
        multi = geom.asMultiPolygon()
        best_area = -1.0
        for poly in multi:
            if poly and len(poly[0]) >= 3:
                a = QgsGeometry.fromPolygonXY(poly).area()
                if a > best_area:
                    best_area = a
                    ring = poly[0]
    else:
        poly = geom.asPolygon()
        if poly and len(poly[0]) >= 3:
            ring = poly[0]

    if not ring or len(ring) < 3:
        return QPolygonF()

    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring = ring[:-1]
    if len(ring) < 3:
        return QPolygonF()

    return QPolygonF([QPointF(pt.x(), pt.y()) for pt in ring])


def extract_layout_item_polygon(source_item) -> Optional[QPolygonF]:
    """Extract a scene-coordinate QPolygonF from a QgsLayoutItemPolygon or QgsLayoutItemShape."""
    if source_item is None:
        return None

    if isinstance(source_item, QgsLayoutItemPolygon):
        nodes = source_item.nodes()
        if nodes.count() < 3:
            return None
        return QPolygonF([source_item.mapToScene(pt) for pt in nodes])

    if isinstance(source_item, QgsLayoutItemShape):
        r = source_item.rect()
        st = source_item.shapeType()
        if st == SHAPE_ELLIPSE:
            local_poly = make_ellipse_polygon(r, segments=64, circle=False)
        elif st == SHAPE_TRIANGLE:
            local_poly = QPolygonF(
                [
                    QPointF(r.left(), r.bottom()),
                    QPointF(r.center().x(), r.top()),
                    QPointF(r.right(), r.bottom()),
                ]
            )
        else:
            # Rectangle (or fallback)
            local_poly = QPolygonF(
                [r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()]
            )
        if local_poly.count() < 3:
            return None
        return QPolygonF([source_item.mapToScene(pt) for pt in local_poly])

    return None


def find_layout_view(layout) -> Optional[QgsLayoutView]:
    """Return the active QgsLayoutView for a QgsLayout, or None if headless."""
    if layout is None:
        return None
    for v in layout.views():
        if isinstance(v, QgsLayoutView):
            return v
    return None


def list_pickable_layout_shapes(layout, exclude_item=None) -> List:
    """Return all QgsLayoutItemPolygon and QgsLayoutItemShape items on layout."""
    if layout is None:
        return []
    result = []
    for item in layout.items():
        if item is exclude_item:
            continue
        if isinstance(item, (QgsLayoutItemPolygon, QgsLayoutItemShape)):
            result.append(item)
    return result


def _create_preview_rubber_band() -> QGraphicsPolygonItem:
    rb = QGraphicsPolygonItem()
    pen = QPen(QColor(37, 99, 235), 1.5, PEN_STYLE_DASH)
    pen.setCosmetic(True)
    rb.setPen(pen)
    rb.setBrush(QBrush(QColor(37, 99, 235, 40), BRUSH_STYLE_SOLID))
    rb.setZValue(10000)
    return rb


# ---------------------------------------------------------------------------
# Interactive QgsLayoutViewTool subclasses
# ---------------------------------------------------------------------------

class _BasePolygonTool(QgsLayoutViewTool):
    """Base tool that restores the previous QgsLayoutViewTool on finish/cancel."""

    def __init__(self, view: QgsLayoutView, name: str, on_polygon: Callable[[QPolygonF], None]):
        super().__init__(view, name)
        self._previous_tool = view.tool()
        self._on_polygon = on_polygon
        self._rubber_band: Optional[QGraphicsPolygonItem] = None

    def _clear_rubber_band(self):
        if self._rubber_band is not None:
            scene = self._rubber_band.scene()
            if scene is not None:
                scene.removeItem(self._rubber_band)
            self._rubber_band = None

    def _finish_tool(self):
        self._clear_rubber_band()
        v = self.view()
        if v is not None and self._previous_tool is not None:
            v.setTool(self._previous_tool)

    def deactivate(self):
        self._clear_rubber_band()
        super().deactivate()

    def keyPressEvent(self, event):
        if event.key() == KEY_ESCAPE:
            event.accept()
            self._finish_tool()
            return
        super().keyPressEvent(event)


class FreehandPolygonViewTool(_BasePolygonTool):
    """Click-and-drag freehand polygon tracing tool for Print Layout."""

    def __init__(self, view: QgsLayoutView, on_polygon: Callable[[QPolygonF], None]):
        super().__init__(view, "Freehand Polygon Text", on_polygon)
        self.setCursor(CURSOR_CROSS)
        self._drawing = False
        self._points: List[QPointF] = []

    def layoutPressEvent(self, event):
        if event.button() != MOUSE_LEFT:
            return
        pt = event.layoutPoint()
        self._drawing = True
        self._points = [pt]
        self._clear_rubber_band()
        self._rubber_band = _create_preview_rubber_band()
        self._rubber_band.setPolygon(QPolygonF(self._points))
        self.layout().addItem(self._rubber_band)
        event.accept()

    def layoutMoveEvent(self, event):
        if not self._drawing:
            return
        pt = event.layoutPoint()
        if self._points:
            dx = pt.x() - self._points[-1].x()
            dy = pt.y() - self._points[-1].y()
            if dx * dx + dy * dy < 0.25:  # skip sub-0.5mm micro-jitter
                return
        self._points.append(pt)
        if self._rubber_band is not None:
            self._rubber_band.setPolygon(QPolygonF(self._points))
        event.accept()

    def layoutReleaseEvent(self, event):
        if not self._drawing or event.button() != MOUSE_LEFT:
            return
        self._drawing = False
        poly = simplify_freehand_polygon(self._points, tolerance_mm=0.6)
        self._finish_tool()
        if poly.count() >= 3 and self._on_polygon is not None:
            self._on_polygon(poly)
        event.accept()


class DragShapeViewTool(_BasePolygonTool):
    """Click-and-drag preset shape tool (Ellipse/Circle, Star, Pentagon, Hexagon).

    Hold Shift for 1:1 proportions; press R (or hold Alt) while drawing a
    Hexagon to toggle Flat-top (0 deg) vs Pointy-top (30 deg).
    """

    def __init__(
        self,
        view: QgsLayoutView,
        shape_key: str,
        on_polygon: Callable[[QPolygonF], None],
    ):
        super().__init__(view, f"Draw {shape_key.title()}", on_polygon)
        self.setCursor(CURSOR_CROSS)
        self._shape_key = shape_key
        self._drawing = False
        self._start_pt = QPointF()
        self._last_pt = QPointF()
        self._last_modifiers = None
        self._flipped_orientation = False
        self._last_poly = QPolygonF()

    def _rotation_offset(self, modifiers) -> float:
        alt_held = bool(modifiers & MOD_ALT) if modifiers is not None else False
        flipped = self._flipped_orientation ^ alt_held
        return 30.0 if flipped else 0.0

    def _update_preview(self):
        rect = QRectF(self._start_pt, self._last_pt).normalized()
        constrain = (
            bool(self._last_modifiers & MOD_SHIFT)
            if self._last_modifiers is not None
            else False
        )
        self._last_poly = make_preset_polygon(
            self._shape_key,
            rect,
            constrain_square=constrain,
            rotation_offset_deg=self._rotation_offset(self._last_modifiers),
        )
        if self._rubber_band is not None:
            self._rubber_band.setPolygon(self._last_poly)

    def keyPressEvent(self, event):
        if event.key() == KEY_R and self._drawing:
            self._flipped_orientation = not self._flipped_orientation
            self._update_preview()
            event.accept()
            return
        super().keyPressEvent(event)

    def layoutPressEvent(self, event):
        if event.button() != MOUSE_LEFT:
            return
        self._drawing = True
        self._start_pt = event.layoutPoint()
        self._last_pt = self._start_pt
        self._last_modifiers = event.modifiers()
        self._flipped_orientation = False
        self._last_poly = QPolygonF()
        self._clear_rubber_band()
        self._rubber_band = _create_preview_rubber_band()
        self.layout().addItem(self._rubber_band)
        event.accept()

    def layoutMoveEvent(self, event):
        if not self._drawing:
            return
        self._last_pt = event.layoutPoint()
        self._last_modifiers = event.modifiers()
        self._update_preview()
        event.accept()

    def layoutReleaseEvent(self, event):
        if not self._drawing or event.button() != MOUSE_LEFT:
            return
        self._drawing = False
        self._last_pt = event.layoutPoint()
        self._last_modifiers = event.modifiers()
        rect = QRectF(self._start_pt, self._last_pt).normalized()
        constrain = bool(self._last_modifiers & MOD_SHIFT)
        poly = make_preset_polygon(
            self._shape_key,
            rect,
            constrain_square=constrain,
            rotation_offset_deg=self._rotation_offset(self._last_modifiers),
        )
        self._finish_tool()
        if poly.count() >= 3 and self._on_polygon is not None:
            self._on_polygon(poly)
        event.accept()


class PickExistingPolygonViewTool(_BasePolygonTool):
    """Click an existing polygon or shape item on the layout to copy its boundary."""

    def __init__(
        self,
        view: QgsLayoutView,
        exclude_item,
        on_polygon: Callable[[QPolygonF], None],
    ):
        super().__init__(view, "Pick Existing Polygon", on_polygon)
        self.setCursor(CURSOR_POINTING)
        self._exclude_item = exclude_item

    def layoutPressEvent(self, event):
        if event.button() != MOUSE_LEFT:
            return
        pt = event.layoutPoint()
        layout = self.layout()
        picked_poly = None
        if layout is not None:
            for item in layout.items(pt):
                if item is self._exclude_item:
                    continue
                if isinstance(item, (QgsLayoutItemPolygon, QgsLayoutItemShape)):
                    picked_poly = extract_layout_item_polygon(item)
                    if picked_poly is not None and picked_poly.count() >= 3:
                        break
        self._finish_tool()
        if picked_poly is not None and self._on_polygon is not None:
            self._on_polygon(picked_poly)
        event.accept()


# ---------------------------------------------------------------------------
# QgsLayoutViewRubberBand subclasses for native Toolbox dropdown tools
# ---------------------------------------------------------------------------

class FreehandLayoutRubberBand(QgsLayoutViewRubberBand):
    """Live freehand polygon rubber band used by the Toolbox Freehand tool."""

    def __init__(self, view: QgsLayoutView, on_finish: Callable[[QPolygonF], None]):
        super().__init__(view)
        self._on_finish = on_finish
        self._points: List[QPointF] = []
        self._item: Optional[QGraphicsPolygonItem] = None

    def create(self, view: QgsLayoutView):
        return FreehandLayoutRubberBand(view, self._on_finish)

    def _remove_item(self):
        if self._item is not None:
            scene = self._item.scene()
            if scene is not None:
                scene.removeItem(self._item)
            self._item = None

    def start(self, position: QPointF, modifiers):
        self._remove_item()
        self._points = [QPointF(position)]
        self._item = _create_preview_rubber_band()
        self._item.setPolygon(QPolygonF(self._points))
        if self.layout() is not None:
            self.layout().addItem(self._item)

    def update(self, position: QPointF, modifiers):
        if not self._points:
            self._points = [QPointF(position)]
        else:
            dx = position.x() - self._points[-1].x()
            dy = position.y() - self._points[-1].y()
            if dx * dx + dy * dy >= 0.25:
                self._points.append(QPointF(position))
        if self._item is not None:
            self._item.setPolygon(QPolygonF(self._points))

    def finish(self, position: QPointF = QPointF(), modifiers=None) -> QRectF:
        if not position.isNull():
            self._points.append(QPointF(position))
        self._remove_item()
        poly = simplify_freehand_polygon(self._points, tolerance_mm=0.6)
        if self._on_finish is not None:
            self._on_finish(poly)
        if poly.count() >= 3:
            return poly.boundingRect()
        return QRectF()


class PresetShapeLayoutRubberBand(QgsLayoutViewRubberBand):
    """Live Ellipse/Star/Pentagon/Hexagon rubber band for Toolbox dropdown tools.

    Hold Shift for 1:1 proportions; press R (or hold Alt) while drawing a
    Hexagon to toggle Flat-top (0 deg) vs Pointy-top (30 deg).
    """

    def __init__(
        self,
        view: QgsLayoutView,
        shape_key: str,
        on_finish: Callable[[QPolygonF], None],
    ):
        super().__init__(view)
        self._shape_key = shape_key
        self._on_finish = on_finish
        self._start_pt = QPointF()
        self._last_pt = QPointF()
        self._last_modifiers = None
        self._flipped_orientation = False
        self._filter_installed = False
        self._item: Optional[QGraphicsPolygonItem] = None

    def create(self, view: QgsLayoutView):
        return PresetShapeLayoutRubberBand(view, self._shape_key, self._on_finish)

    def _rotation_offset(self, modifiers) -> float:
        alt_held = bool(modifiers & MOD_ALT) if modifiers is not None else False
        flipped = self._flipped_orientation ^ alt_held
        return 30.0 if flipped else 0.0

    def _install_key_filter(self):
        v = self.view()
        if v is not None and not self._filter_installed:
            v.installEventFilter(self)
            self._filter_installed = True

    def _remove_key_filter(self):
        v = self.view()
        if v is not None and self._filter_installed:
            v.removeEventFilter(self)
            self._filter_installed = False

    def eventFilter(self, obj, event):
        if event.type() == EVENT_KEY_PRESS and event.key() == KEY_R:
            self._flipped_orientation = not self._flipped_orientation
            self._refresh_item()
            return True
        return super().eventFilter(obj, event)

    def _refresh_item(self):
        if self._item is None:
            return
        rect = QRectF(self._start_pt, self._last_pt).normalized()
        constrain = (
            bool(self._last_modifiers & MOD_SHIFT)
            if self._last_modifiers is not None
            else False
        )
        poly = make_preset_polygon(
            self._shape_key,
            rect,
            constrain_square=constrain,
            rotation_offset_deg=self._rotation_offset(self._last_modifiers),
        )
        self._item.setPolygon(poly)

    def _remove_item(self):
        self._remove_key_filter()
        if self._item is not None:
            scene = self._item.scene()
            if scene is not None:
                scene.removeItem(self._item)
            self._item = None

    def start(self, position: QPointF, modifiers):
        self._remove_item()
        self._start_pt = QPointF(position)
        self._last_pt = QPointF(position)
        self._last_modifiers = modifiers
        self._flipped_orientation = False
        self._item = _create_preview_rubber_band()
        if self.layout() is not None:
            self.layout().addItem(self._item)
        self._install_key_filter()

    def update(self, position: QPointF, modifiers):
        self._last_pt = QPointF(position)
        self._last_modifiers = modifiers
        self._refresh_item()

    def finish(self, position: QPointF = QPointF(), modifiers=None) -> QRectF:
        self._remove_item()
        end_pt = position if not position.isNull() else self._last_pt
        mods = modifiers if modifiers is not None else self._last_modifiers
        rect = QRectF(self._start_pt, end_pt).normalized()
        constrain = bool(mods & MOD_SHIFT) if mods is not None else False
        if rect.width() < 1.0 and rect.height() < 1.0:
            if self._on_finish is not None:
                self._on_finish(QPolygonF())
            return QRectF()
        poly = make_preset_polygon(
            self._shape_key,
            rect,
            constrain_square=constrain,
            rotation_offset_deg=self._rotation_offset(mods),
        )
        if self._on_finish is not None:
            self._on_finish(poly)
        return poly.boundingRect() if poly.count() >= 3 else rect


class PickExistingLayoutRubberBand(QgsLayoutViewRubberBand):
    """Single-click picker rubber band for the Toolbox 'Pick Existing Polygon' tool."""

    def __init__(self, view: QgsLayoutView, on_pick: Callable[[QPointF], None]):
        super().__init__(view)
        self._on_pick = on_pick
        self._start_pt = QPointF()

    def create(self, view: QgsLayoutView):
        return PickExistingLayoutRubberBand(view, self._on_pick)

    def start(self, position: QPointF, modifiers):
        self._start_pt = QPointF(position)

    def update(self, position: QPointF, modifiers):
        pass

    def finish(self, position: QPointF = QPointF(), modifiers=None) -> QRectF:
        pt = position if not position.isNull() else self._start_pt
        if self._on_pick is not None:
            self._on_pick(QPointF(pt))
        # Return a small non-empty rect so QGIS skips the size dialog and
        # immediately calls newItemAddedToLayout(item).
        return QRectF(pt.x(), pt.y(), 10.0, 10.0)
