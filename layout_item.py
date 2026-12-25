# -*- coding: utf-8 -*-
"""Custom node-based Print Layout item that wraps text inside a polygon."""

import os

from qgis.PyQt.QtCore import QPointF, QRectF
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QFontInfo, QIcon, QPen, QPolygonF
from qgis.core import (
    Qgis,
    QgsExpression,
    QgsFillSymbol,
    QgsLayoutItemAbstractMetadata,
    QgsLayoutItemMap,
    QgsLayoutItemPolygon,
    QgsMessageLog,
    QgsTextFormat,
    QgsTextRenderer,
)

from .atlas_sync import project_atlas_feature_to_layout
from .compat import (
    ALIGN_CENTER,
    BRUSH_STYLE_SOLID,
    PEN_STYLE_NO,
    PEN_STYLE_SOLID,
    POLYGON_TEXT_ITEM_TYPE,
    TEXT_HALIGN_CENTER,
    TEXT_HALIGN_LEFT,
    TEXT_HALIGN_RIGHT,
    TEXT_MODE_POINT,
    TEXT_MODE_RECTANGLE,
    TEXT_VALIGN_TOP,
    default_font_family_and_style,
    empty_text_renderer_flags,
    font_from_style,
    is_preview_render,
)
from .text_wrapper import wrap_text_in_polygon


def _icon_path() -> str:
    return os.path.join(os.path.dirname(__file__), "resources", "icon.svg")


def _default_polygon_symbol() -> QgsFillSymbol:
    """Subtle translucent fill + thin blue border so users see the shape while editing."""
    return QgsFillSymbol.createSimple(
        {
            "color": "235,244,255,60",
            "outline_color": "37,99,235,160",
            "outline_width": "0.3",
            "outline_width_unit": "MM",
            "outline_style": "dash",
        }
    )


def _default_text_format() -> QgsTextFormat:
    fmt = QgsTextFormat()
    family, style = default_font_family_and_style()
    font = font_from_style(family, style, 10)
    fmt.setFont(font)
    fmt.setNamedStyle(style)
    fmt.setSize(10.0)
    fmt.setColor(QColor(30, 30, 30))
    return fmt


_HALIGN_MAP = {
    "left": TEXT_HALIGN_LEFT,
    "center": TEXT_HALIGN_CENTER,
    "right": TEXT_HALIGN_RIGHT,
    "justify": TEXT_HALIGN_LEFT,  # Justify handled per-word for non-final lines
}


class PolygonTextLayoutItem(QgsLayoutItemPolygon):
    """Node-based polygon layout item that wraps paragraph text inside its boundary."""

    DEFAULT_TEXT = (
        "Type or paste your paragraph text here. "
        "It will automatically wrap to follow the polygon boundary. "
        "Use the Edit Nodes Item tool anytime to reshape the polygon."
    )

    def __init__(self, polygon_or_layout, layout=None):
        if layout is None:
            super().__init__(polygon_or_layout)
        else:
            super().__init__(polygon_or_layout, layout)

        self._text = self.DEFAULT_TEXT
        self._text_format = _default_text_format()
        self._h_alignment = "justify"
        self._v_alignment = "top"
        self._line_spacing = 1.15
        self._padding_mm = 2.0
        self._multi_span_mode = "widest"
        self._show_polygon = True

        # Dynamic Atlas sync settings
        self._atlas_sync_enabled = False
        self._linked_map_uuid = ""
        self._simplify_tolerance_mm = 0.5
        self._atlas_connected = False
        self._syncing_atlas = False

        self.setSymbol(_default_polygon_symbol())
        self._connect_atlas_signals()

    @classmethod
    def create(cls, layout):
        """Factory method used by QgsLayoutItemRegistry."""
        return cls(layout)

    def type(self) -> int:
        return POLYGON_TEXT_ITEM_TYPE

    def icon(self) -> QIcon:
        return QIcon(_icon_path())

    def displayName(self) -> str:
        if self.id():
            return self.id()
        snippet = self._text.strip().splitlines()[0] if self._text.strip() else ""
        if snippet:
            return snippet[:28] + ("…" if len(snippet) > 28 else "")
        return "Polygon Text Label"

    # ------------------------------------------------------------------
    # Property getters / setters
    # ------------------------------------------------------------------
    def text(self) -> str:
        return self._text

    def setText(self, text: str):
        text = "" if text is None else str(text)
        if text != self._text:
            self._text = text
            self.update()
            self.changed.emit()

    def currentText(self) -> str:
        """Evaluate QGIS [% ... %] expressions in text using layout context."""
        if not self._text:
            return ""
        if "[%" not in self._text:
            return self._text
        ctx = self.createExpressionContext()
        return QgsExpression.replaceExpressionText(self._text, ctx)

    def textFormat(self) -> QgsTextFormat:
        return QgsTextFormat(self._text_format)

    def setTextFormat(self, fmt: QgsTextFormat):
        if fmt is not None:
            self._text_format = QgsTextFormat(fmt)
            self.update()
            self.changed.emit()

    def horizontalAlignment(self) -> str:
        return self._h_alignment

    def setHorizontalAlignment(self, align: str):
        if align in ("left", "center", "right", "justify") and align != self._h_alignment:
            self._h_alignment = align
            self.update()
            self.changed.emit()

    def verticalAlignment(self) -> str:
        return self._v_alignment

    def setVerticalAlignment(self, align: str):
        if align in ("top", "middle", "bottom") and align != self._v_alignment:
            self._v_alignment = align
            self.update()
            self.changed.emit()

    def lineSpacing(self) -> float:
        return self._line_spacing

    def setLineSpacing(self, spacing: float):
        spacing = max(0.5, min(5.0, float(spacing)))
        if abs(spacing - self._line_spacing) > 1e-6:
            self._line_spacing = spacing
            self.update()
            self.changed.emit()

    def paddingMm(self) -> float:
        return self._padding_mm

    def setPaddingMm(self, padding: float):
        padding = max(0.0, float(padding))
        if abs(padding - self._padding_mm) > 1e-6:
            self._padding_mm = padding
            self.update()
            self.changed.emit()

    def multiSpanMode(self) -> str:
        return self._multi_span_mode

    def setMultiSpanMode(self, mode: str):
        if mode in ("widest", "all") and mode != self._multi_span_mode:
            self._multi_span_mode = mode
            self.update()
            self.changed.emit()

    def showPolygon(self) -> bool:
        return self._show_polygon

    def setShowPolygon(self, show: bool):
        show = bool(show)
        if show != self._show_polygon:
            self._show_polygon = show
            self.update()
            self.changed.emit()

    # ------------------------------------------------------------------
    # Dynamic Atlas sync
    # ------------------------------------------------------------------
    def atlasSyncEnabled(self) -> bool:
        return self._atlas_sync_enabled

    def setAtlasSyncEnabled(self, enabled: bool):
        enabled = bool(enabled)
        if enabled != self._atlas_sync_enabled:
            self._atlas_sync_enabled = enabled
            self._connect_atlas_signals()
            if enabled:
                self.syncFromAtlas()
            self.changed.emit()

    def linkedMapUuid(self) -> str:
        return self._linked_map_uuid

    def setLinkedMapUuid(self, uuid_str: str):
        uuid_str = "" if uuid_str is None else str(uuid_str)
        if uuid_str != self._linked_map_uuid:
            self._linked_map_uuid = uuid_str
            if self._atlas_sync_enabled:
                self.syncFromAtlas()
            self.changed.emit()

    def linkedMap(self):
        """Return the linked QgsLayoutItemMap in this layout, or None."""
        layout = self.layout()
        if layout is None or not self._linked_map_uuid:
            return None
        item = layout.itemByUuid(self._linked_map_uuid)
        if isinstance(item, QgsLayoutItemMap):
            return item
        return None

    def simplifyToleranceMm(self) -> float:
        return self._simplify_tolerance_mm

    def setSimplifyToleranceMm(self, tol: float):
        tol = max(0.0, float(tol))
        if abs(tol - self._simplify_tolerance_mm) > 1e-6:
            self._simplify_tolerance_mm = tol
            if self._atlas_sync_enabled:
                self.syncFromAtlas()
            self.changed.emit()

    def _connect_atlas_signals(self):
        if self._atlas_connected:
            return
        layout = self.layout()
        if layout is None:
            return
        try:
            report_ctx = layout.reportContext()
            if report_ctx is not None:
                report_ctx.changed.connect(self._on_atlas_changed)
                self._atlas_connected = True
        except (AttributeError, RuntimeError, TypeError) as exc:
            QgsMessageLog.logMessage(
                f"Could not connect atlas signal: {exc}",
                "Polygon Text Label",
            )

    def _on_atlas_changed(self):
        if self._atlas_sync_enabled:
            self.syncFromAtlas()

    def setScenePolygon(self, scene_poly: QPolygonF) -> bool:
        """Replace polygon nodes from a QPolygonF in layout scene coordinates."""
        if scene_poly is None or scene_poly.count() < 3:
            return False
        bbox = scene_poly.boundingRect()
        local_poly = QPolygonF(
            [
                QPointF(pt.x() - bbox.left(), pt.y() - bbox.top())
                for pt in scene_poly
            ]
        )
        self.setItemRotation(0.0)
        self.setPos(bbox.topLeft())
        self.setNodes(local_poly)
        self.update()
        self.changed.emit()
        return True

    def syncFromAtlas(self) -> bool:
        """Project current Atlas feature onto layout and update polygon nodes."""
        if self._syncing_atlas:
            return False
        layout = self.layout()
        linked_map = self.linkedMap()
        if layout is None or linked_map is None:
            return False

        self._syncing_atlas = True
        try:
            scene_poly = project_atlas_feature_to_layout(
                layout,
                linked_map,
                simplify_tolerance_mm=self._simplify_tolerance_mm,
                clip_to_map=True,
            )
            return self.setScenePolygon(scene_poly)
        finally:
            self._syncing_atlas = False

    def refresh(self):
        """Called by QGIS on layout/atlas refresh."""
        super().refresh()
        if self._atlas_sync_enabled:
            self.syncFromAtlas()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def _draw(self, context, itemStyle=None):
        """Render optional polygon fill/stroke, then polygon-wrapped text."""
        if self._show_polygon:
            super()._draw(context, itemStyle)

        nodes = self.nodes()
        if nodes.count() < 3:
            return

        rendered_text = self.currentText()
        if not rendered_text or not rendered_text.strip():
            return

        rc = context.renderContext()
        painter = rc.painter()
        if painter is None:
            return

        scale_factor = rc.scaleFactor()
        if scale_factor <= 0.0:
            scale_factor = 1.0

        fmt = self._text_format
        line_h_px = QgsTextRenderer.textHeight(
            rc, fmt, ["Ag"], TEXT_MODE_POINT
        )
        if line_h_px <= 0.0:
            return
        line_h_mm = line_h_px / scale_factor

        def measure_mm(s: str) -> float:
            return QgsTextRenderer.textWidth(rc, fmt, [s]) / scale_factor

        wrap_res = wrap_text_in_polygon(
            polygon_or_geom=nodes,
            text=rendered_text,
            measure_width=measure_mm,
            line_height_mm=line_h_mm,
            line_spacing=self._line_spacing,
            padding_mm=self._padding_mm,
            multi_span_mode=self._multi_span_mode,
            v_alignment=self._v_alignment,
        )

        # Respect render context's vector text vs outlines preference
        draw_as_outlines = True
        try:
            always_text = getattr(
                getattr(Qgis, "TextRenderFormat", None), "AlwaysText", None
            )
            if always_text is not None and rc.textRenderFormat() == always_text:
                draw_as_outlines = False
        except (AttributeError, RuntimeError, TypeError):
            draw_as_outlines = True

        flags = empty_text_renderer_flags()
        qgis_halign = _HALIGN_MAP.get(self._h_alignment, TEXT_HALIGN_LEFT)

        painter.save()
        try:
            # QgsLayoutNodesItem::draw() has already scaled painter into
            # painter-dot units (mm * scale_factor), matching QgsTextRenderer.
            box_h_px = line_h_px * 1.35

            for line in wrap_res.lines:
                y_px = line.y * scale_factor
                if (
                    self._h_alignment == "justify"
                    and len(line.words) > 1
                    and not line.is_paragraph_end
                ):
                    total_words_mm = sum(line.word_widths)
                    extra_mm = max(0.0, line.width - total_words_mm)
                    gap_mm = extra_mm / (len(line.words) - 1)
                    cur_x_mm = line.x0
                    for word, w_mm in zip(line.words, line.word_widths):
                        word_rect = QRectF(
                            cur_x_mm * scale_factor,
                            y_px,
                            max(w_mm + 2.0, 4.0) * scale_factor,
                            box_h_px,
                        )
                        QgsTextRenderer.drawText(
                            word_rect,
                            0.0,
                            TEXT_HALIGN_LEFT,
                            [word],
                            rc,
                            fmt,
                            draw_as_outlines,
                            TEXT_VALIGN_TOP,
                            flags,
                        )
                        cur_x_mm += w_mm + gap_mm
                else:
                    rect_px = QRectF(
                        line.x0 * scale_factor,
                        y_px,
                        max(line.width, 0.1) * scale_factor,
                        box_h_px,
                    )
                    QgsTextRenderer.drawText(
                        rect_px,
                        0.0,
                        qgis_halign,
                        [line.text],
                        rc,
                        fmt,
                        draw_as_outlines,
                        TEXT_VALIGN_TOP,
                        flags,
                    )
        finally:
            painter.restore()

        # Subtle preview-only overflow indicator (never shown on export)
        layout = self.layout()
        layout_rc = layout.renderContext() if layout is not None else None
        if wrap_res.has_overflow and is_preview_render(layout_rc):
            self._draw_overflow_badge(painter, scale_factor)

    def _draw_overflow_badge(self, painter, scale_factor: float):
        """Draw a small red '+' badge at bottom-right of item rect in preview mode."""
        rect = self.rect()
        size = 3.6 * scale_factor
        margin = 0.5 * scale_factor
        badge = QRectF(
            rect.right() * scale_factor - size - margin,
            rect.bottom() * scale_factor - size - margin,
            size,
            size,
        )
        painter.save()
        try:
            painter.setPen(QPen(PEN_STYLE_NO))
            painter.setBrush(QBrush(QColor(220, 38, 38, 220), BRUSH_STYLE_SOLID))
            painter.drawRoundedRect(badge, 0.7 * scale_factor, 0.7 * scale_factor)

            pen = QPen(QColor(255, 255, 255), 0.55 * scale_factor, PEN_STYLE_SOLID)
            painter.setPen(pen)
            cx = badge.center().x()
            cy = badge.center().y()
            arm = size * 0.28
            painter.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
            painter.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))
        finally:
            painter.restore()

    # ------------------------------------------------------------------
    # XML Serialization
    # ------------------------------------------------------------------
    def writePropertiesToElement(self, element, document, context) -> bool:
        if not super().writePropertiesToElement(element, document, context):
            return False

        element.setAttribute("ptl_text", self._text)
        element.setAttribute("ptl_halign", self._h_alignment)
        element.setAttribute("ptl_valign", self._v_alignment)
        element.setAttribute("ptl_line_spacing", str(self._line_spacing))
        element.setAttribute("ptl_padding_mm", str(self._padding_mm))
        element.setAttribute("ptl_multi_span", self._multi_span_mode)
        element.setAttribute("ptl_show_polygon", "1" if self._show_polygon else "0")
        element.setAttribute("ptl_atlas_sync", "1" if self._atlas_sync_enabled else "0")
        element.setAttribute("ptl_linked_map_uuid", self._linked_map_uuid)
        element.setAttribute("ptl_simplify_mm", str(self._simplify_tolerance_mm))

        fmt_elem = self._text_format.writeXml(document, context)
        element.appendChild(fmt_elem)
        return True

    def readPropertiesFromElement(self, element, document, context) -> bool:
        if not super().readPropertiesFromElement(element, document, context):
            return False

        self._text = element.attribute("ptl_text", self.DEFAULT_TEXT)
        self._h_alignment = element.attribute("ptl_halign", "justify")
        self._v_alignment = element.attribute("ptl_valign", "top")
        try:
            self._line_spacing = float(element.attribute("ptl_line_spacing", "1.15"))
        except ValueError:
            self._line_spacing = 1.15
        try:
            self._padding_mm = float(element.attribute("ptl_padding_mm", "2.0"))
        except ValueError:
            self._padding_mm = 2.0
        self._multi_span_mode = element.attribute("ptl_multi_span", "widest")
        self._show_polygon = element.attribute("ptl_show_polygon", "1") == "1"
        self._atlas_sync_enabled = element.attribute("ptl_atlas_sync", "0") == "1"
        self._linked_map_uuid = element.attribute("ptl_linked_map_uuid", "")
        try:
            self._simplify_tolerance_mm = float(
                element.attribute("ptl_simplify_mm", "0.5")
            )
        except ValueError:
            self._simplify_tolerance_mm = 0.5

        fmt_elem = element.firstChildElement("text-style")
        if not fmt_elem.isNull():
            fmt = QgsTextFormat()
            fmt.readXml(fmt_elem, context)
            self._text_format = fmt

        self._connect_atlas_signals()
        return True


class PolygonTextItemMetadata(QgsLayoutItemAbstractMetadata):
    """Core registry metadata for PolygonTextLayoutItem."""

    def __init__(self):
        super().__init__(
            POLYGON_TEXT_ITEM_TYPE,
            "Polygon Text Label",
            "Polygon Text Labels",
        )

    def createItem(self, layout):
        return PolygonTextLayoutItem.create(layout)
