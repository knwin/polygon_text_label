# -*- coding: utf-8 -*-
"""Print Layout Designer properties widget and GUI metadata for Polygon Text Label."""

import os

from qgis.PyQt.QtCore import QPointF, QRectF
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QFontInfo, QIcon, QPen, QPolygonF
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFontComboBox,
    QFormLayout,
    QGraphicsPolygonItem,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)
from qgis.core import Qgis, QgsLayoutItemPolygon, QgsLayoutItemShape
from qgis.gui import (
    QgsCollapsibleGroupBox,
    QgsColorButton,
    QgsDoubleSpinBox,
    QgsExpressionBuilderDialog,
    QgsFontButton,
    QgsLayoutItemAbstractGuiMetadata,
    QgsLayoutItemBaseWidget,
    QgsLayoutItemComboBox,
    QgsLayoutItemGuiGroup,
    QgsLayoutItemPropertiesWidget,
    QgsSymbolButton,
)

from .compat import (
    BRUSH_STYLE_SOLID,
    LAYOUT_MAP_ITEM_TYPE,
    PEN_STYLE_DASH,
    POLYGON_TEXT_ITEM_TYPE,
    dialog_accepted,
    font_from_style,
    font_style_string,
    font_styles,
)
from .layout_item import PolygonTextLayoutItem
from .shape_tools import (
    DragShapeViewTool,
    FreehandLayoutRubberBand,
    FreehandPolygonViewTool,
    PickExistingLayoutRubberBand,
    PickExistingPolygonViewTool,
    PresetShapeLayoutRubberBand,
    extract_layout_item_polygon,
    find_layout_view,
    list_pickable_layout_shapes,
    make_preset_polygon,
)

POLYGON_TEXT_GROUP_ID = "polygon_text_label_group"


def _icon_path(filename: str = "icon.svg") -> str:
    return os.path.join(os.path.dirname(__file__), "resources", filename)


class PolygonTextItemWidget(QgsLayoutItemBaseWidget):
    """Properties panel for configuring a PolygonTextLayoutItem in Print Layout."""

    def __init__(self, item: PolygonTextLayoutItem):
        super().__init__(None, item)
        self._item = item
        self._updating = False
        self._active_view_tool = None

        self._build_ui()
        self._connect_signals()
        self._sync_from_item()

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(6)

        # 1. Text Content
        text_group = QgsCollapsibleGroupBox("Main Properties")
        text_layout = QVBoxLayout(text_group)

        self._text_edit = QPlainTextEdit()
        self._text_edit.setMinimumHeight(110)
        self._text_edit.setPlaceholderText(
            "Enter paragraph text here. Supports QGIS expressions like [% @atlas_pagename %]."
        )
        text_layout.addWidget(self._text_edit)

        expr_row = QHBoxLayout()
        self._expr_btn = QPushButton("Insert or Edit an Expression...")
        expr_row.addWidget(self._expr_btn)
        text_layout.addLayout(expr_row)
        main_layout.addWidget(text_group)

        # 2. Appearance & Wrapping
        appear_group = QgsCollapsibleGroupBox("Appearance & Wrapping")
        appear_form = QFormLayout(appear_group)

        self._font_family_combo = QFontComboBox()
        appear_form.addRow("Font:", self._font_family_combo)

        self._font_style_combo = QComboBox()
        appear_form.addRow("Style:", self._font_style_combo)

        size_color_row = QHBoxLayout()
        self._font_size_spin = QgsDoubleSpinBox()
        self._font_size_spin.setRange(1.0, 500.0)
        self._font_size_spin.setSingleStep(0.5)
        self._font_size_spin.setDecimals(1)
        self._font_size_spin.setSuffix(" pt")
        size_color_row.addWidget(self._font_size_spin, 1)

        self._font_color_btn = QgsColorButton()
        self._font_color_btn.setAllowOpacity(True)
        self._font_color_btn.setColorDialogTitle("Select Text Color")
        size_color_row.addWidget(self._font_color_btn, 1)
        appear_form.addRow("Size / Color:", size_color_row)

        self._font_btn = QgsFontButton()
        self._font_btn.setMode(QgsFontButton.ModeTextRenderer)
        appear_form.addRow("Advanced format:", self._font_btn)

        self._halign_combo = QComboBox()
        self._halign_combo.addItem("Justify (hug edges)", "justify")
        self._halign_combo.addItem("Left", "left")
        self._halign_combo.addItem("Center", "center")
        self._halign_combo.addItem("Right", "right")
        appear_form.addRow("Horizontal alignment:", self._halign_combo)

        self._valign_combo = QComboBox()
        self._valign_combo.addItem("Top", "top")
        self._valign_combo.addItem("Middle", "middle")
        self._valign_combo.addItem("Bottom", "bottom")
        appear_form.addRow("Vertical alignment:", self._valign_combo)

        self._line_spacing_spin = QgsDoubleSpinBox()
        self._line_spacing_spin.setRange(0.5, 4.0)
        self._line_spacing_spin.setSingleStep(0.05)
        self._line_spacing_spin.setDecimals(2)
        self._line_spacing_spin.setSuffix(" ×")
        appear_form.addRow("Line spacing:", self._line_spacing_spin)

        self._padding_spin = QgsDoubleSpinBox()
        self._padding_spin.setRange(0.0, 100.0)
        self._padding_spin.setSingleStep(0.5)
        self._padding_spin.setDecimals(2)
        self._padding_spin.setSuffix(" mm")
        appear_form.addRow("Inner padding:", self._padding_spin)

        self._multispan_combo = QComboBox()
        self._multispan_combo.addItem("Widest span per line", "widest")
        self._multispan_combo.addItem("Fill all spans", "all")
        appear_form.addRow("Concave rows:", self._multispan_combo)

        main_layout.addWidget(appear_group)

        # 3. Polygon Style
        poly_group = QgsCollapsibleGroupBox("Polygon Boundary")
        poly_form = QFormLayout(poly_group)

        self._show_poly_chk = QCheckBox("Show polygon fill & outline")
        poly_form.addRow(self._show_poly_chk)

        self._symbol_btn = QgsSymbolButton()
        try:
            self._symbol_btn.setSymbolType(Qgis.SymbolType.Fill)
        except AttributeError:
            from qgis.core import QgsSymbol
            self._symbol_btn.setSymbolType(QgsSymbol.Fill)
        poly_form.addRow("Style:", self._symbol_btn)

        # Draw / Reshape shape options
        self._shape_combo = QComboBox()
        self._shape_combo.addItem("Freehand", "freehand")
        self._shape_combo.addItem("Ellipse / Circle", "ellipse")
        self._shape_combo.addItem("Circle (1:1)", "circle")
        self._shape_combo.addItem("Star (5-point)", "star")
        self._shape_combo.addItem("Pentagon", "pentagon")
        self._shape_combo.addItem("Hexagon (Flat-top)", "hexagon_flat")
        self._shape_combo.addItem("Hexagon (Pointy-top)", "hexagon_pointy")
        poly_form.addRow("Shape mode:", self._shape_combo)

        shape_btn_row = QHBoxLayout()
        self._draw_shape_btn = QPushButton("Draw on Layout")
        self._draw_shape_btn.setToolTip(
            "Click and drag on the layout page to draw the selected shape "
            "(hold Shift for 1:1, press R or hold Alt to flip Hexagon orientation, Esc to cancel)."
        )
        self._apply_shape_btn = QPushButton("Apply to Box")
        self._apply_shape_btn.setToolTip(
            "Reshape this item's current bounding box into the selected preset shape."
        )
        shape_btn_row.addWidget(self._draw_shape_btn)
        shape_btn_row.addWidget(self._apply_shape_btn)
        poly_form.addRow("", shape_btn_row)

        # Pick / Copy from existing polygon or shape on the layout
        pick_row = QHBoxLayout()
        self._existing_shape_combo = QComboBox()
        self._existing_shape_combo.setToolTip(
            "Existing polygon or shape items on this Print Layout."
        )
        self._copy_existing_btn = QPushButton("Copy")
        self._copy_existing_btn.setToolTip(
            "Copy the selected layout polygon/shape boundary into this item."
        )
        self._pick_on_layout_btn = QPushButton("Pick on Layout")
        self._pick_on_layout_btn.setToolTip(
            "Click any existing polygon or shape on the layout page to copy its boundary (Esc to cancel)."
        )
        pick_row.addWidget(self._existing_shape_combo, 1)
        pick_row.addWidget(self._copy_existing_btn)
        pick_row.addWidget(self._pick_on_layout_btn)
        poly_form.addRow("From layout:", pick_row)

        tip = QLabel(
            "Tip: Hold Shift while dragging for 1:1 proportions, press R (or hold Alt) "
            "while drawing a Hexagon to toggle Flat-top / Pointy-top, or use 'Edit Nodes Item' to tweak vertices."
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: gray; font-size: 11px;")
        poly_form.addRow(tip)

        main_layout.addWidget(poly_group)

        # 4. Dynamic Atlas Sync
        atlas_group = QgsCollapsibleGroupBox("Dynamic Atlas Sync")
        atlas_group.setCollapsed(True)
        atlas_form = QFormLayout(atlas_group)

        self._atlas_chk = QCheckBox("Auto-update polygon from Atlas feature")
        atlas_form.addRow(self._atlas_chk)

        self._map_combo = QgsLayoutItemComboBox(None, self._item.layout())
        self._map_combo.setItemType(LAYOUT_MAP_ITEM_TYPE)
        atlas_form.addRow("Linked map:", self._map_combo)

        self._simplify_spin = QgsDoubleSpinBox()
        self._simplify_spin.setRange(0.0, 20.0)
        self._simplify_spin.setSingleStep(0.25)
        self._simplify_spin.setDecimals(2)
        self._simplify_spin.setSuffix(" mm")
        atlas_form.addRow("Simplify tolerance:", self._simplify_spin)

        self._sync_now_btn = QPushButton("Sync Polygon Now")
        atlas_form.addRow(self._sync_now_btn)

        main_layout.addWidget(atlas_group)

        # 5. Standard QGIS Layout Item Properties (Position, Rotation, Opacity, ID)
        self._item_props_widget = QgsLayoutItemPropertiesWidget(self, self._item)
        main_layout.addWidget(self._item_props_widget)
        main_layout.addStretch(1)

    def _connect_signals(self):
        self._text_edit.textChanged.connect(self._on_text_changed)
        self._expr_btn.clicked.connect(self._on_insert_expression)
        self._font_family_combo.currentFontChanged.connect(
            self._on_font_family_changed
        )
        self._font_style_combo.currentIndexChanged.connect(
            self._on_font_style_changed
        )
        self._font_size_spin.valueChanged.connect(self._on_font_size_changed)
        self._font_color_btn.colorChanged.connect(self._on_font_color_changed)
        self._font_btn.changed.connect(self._on_font_changed)
        self._halign_combo.currentIndexChanged.connect(self._on_halign_changed)
        self._valign_combo.currentIndexChanged.connect(self._on_valign_changed)
        self._line_spacing_spin.valueChanged.connect(self._on_line_spacing_changed)
        self._padding_spin.valueChanged.connect(self._on_padding_changed)
        self._multispan_combo.currentIndexChanged.connect(self._on_multispan_changed)
        self._show_poly_chk.toggled.connect(self._on_show_poly_toggled)
        self._symbol_btn.changed.connect(self._on_symbol_changed)
        self._shape_combo.currentIndexChanged.connect(self._on_shape_mode_changed)
        self._draw_shape_btn.clicked.connect(self._on_draw_shape_clicked)
        self._apply_shape_btn.clicked.connect(self._on_apply_shape_clicked)
        self._copy_existing_btn.clicked.connect(self._on_copy_existing_clicked)
        self._pick_on_layout_btn.clicked.connect(self._on_pick_on_layout_clicked)
        self._atlas_chk.toggled.connect(self._on_atlas_toggled)
        self._map_combo.itemChanged.connect(self._on_map_changed)
        self._simplify_spin.valueChanged.connect(self._on_simplify_changed)
        self._sync_now_btn.clicked.connect(self._on_sync_now)

    def setNewItem(self, item) -> bool:
        """Switch this widget to edit another PolygonTextLayoutItem."""
        if not isinstance(item, PolygonTextLayoutItem):
            return False
        self._item = item
        self._item_props_widget.setItem(item)
        self._map_combo.setCurrentLayout(item.layout())
        self._sync_from_item()
        return True

    def _sync_from_item(self):
        if self._item is None:
            return
        self._updating = True
        try:
            self._text_edit.setPlainText(self._item.text())
            self._sync_font_controls(self._item.textFormat())

            idx = self._halign_combo.findData(self._item.horizontalAlignment())
            if idx >= 0:
                self._halign_combo.setCurrentIndex(idx)

            idx = self._valign_combo.findData(self._item.verticalAlignment())
            if idx >= 0:
                self._valign_combo.setCurrentIndex(idx)

            self._line_spacing_spin.setValue(self._item.lineSpacing())
            self._padding_spin.setValue(self._item.paddingMm())

            idx = self._multispan_combo.findData(self._item.multiSpanMode())
            if idx >= 0:
                self._multispan_combo.setCurrentIndex(idx)

            self._show_poly_chk.setChecked(self._item.showPolygon())
            self._symbol_btn.setEnabled(self._item.showPolygon())
            if self._item.symbol() is not None:
                self._symbol_btn.setSymbol(self._item.symbol().clone())

            self._refresh_existing_shapes_combo()
            self._on_shape_mode_changed()

            atlas_on = self._item.atlasSyncEnabled()
            self._atlas_chk.setChecked(atlas_on)
            self._map_combo.setItem(self._item.linkedMap())
            self._simplify_spin.setValue(self._item.simplifyToleranceMm())
            self._update_atlas_controls_enabled(atlas_on)
        finally:
            self._updating = False

    def _update_atlas_controls_enabled(self, enabled: bool):
        self._map_combo.setEnabled(enabled)
        self._simplify_spin.setEnabled(enabled)
        self._sync_now_btn.setEnabled(enabled)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------
    def _on_text_changed(self):
        if self._updating or self._item is None:
            return
        self._item.setText(self._text_edit.toPlainText())

    def _on_insert_expression(self):
        if self._item is None:
            return
        ctx = self._item.createExpressionContext()
        layer = None
        layout = self._item.layout()
        if layout is not None and layout.reportContext() is not None:
            layer = layout.reportContext().layer()

        dlg = QgsExpressionBuilderDialog(
            layer, "", self, "generic", ctx
        )
        dlg.setWindowTitle("Insert Expression")
        if dialog_accepted(dlg):
            expr = dlg.expressionText().strip()
            if expr:
                self._text_edit.insertPlainText(f"[% {expr} %]")

    def _sync_font_controls(self, fmt):
        """Sync Font family, Style, Size, Color, and QgsFontButton from fmt."""
        font = fmt.font()
        resolved_family = QFontInfo(font).family() or font.family()
        style = fmt.namedStyle() or font_style_string(font)

        self._font_family_combo.setCurrentFont(QFont(resolved_family))
        # Use the exact family selected by QFontComboBox so QFontDatabase finds its styles
        actual_family = self._font_family_combo.currentFont().family()
        self._populate_font_styles(actual_family, style)
        actual_style = self._font_style_combo.currentText()

        # Ensure QgsFontButton always receives a real family + non-empty namedStyle
        if not fmt.namedStyle() or fmt.font().family() != actual_family:
            fmt.setFont(font_from_style(actual_family, actual_style, fmt.size()))
            fmt.setNamedStyle(actual_style)

        self._font_size_spin.setValue(fmt.size())
        self._font_color_btn.setColor(fmt.color())
        self._font_btn.setTextFormat(fmt)

    def _populate_font_styles(self, family: str, preferred_style: str = ""):
        styles = font_styles(family)
        self._font_style_combo.clear()
        for s in styles:
            self._font_style_combo.addItem(s)
        idx = self._font_style_combo.findText(preferred_style)
        if idx < 0:
            for fallback in ("Regular", "Normal", "Book"):
                idx = self._font_style_combo.findText(fallback)
                if idx >= 0:
                    break
        if idx >= 0:
            self._font_style_combo.setCurrentIndex(idx)

    def _on_font_family_changed(self, qfont: QFont):
        if self._updating or self._item is None:
            return
        family = qfont.family()
        cur_style = self._font_style_combo.currentText()
        self._updating = True
        try:
            self._populate_font_styles(family, cur_style)
        finally:
            self._updating = False

        style = self._font_style_combo.currentText()
        fmt = self._item.textFormat()
        new_font = font_from_style(family, style, fmt.size())
        fmt.setFont(new_font)
        fmt.setNamedStyle(style)
        self._apply_text_format(fmt)

    def _on_font_style_changed(self):
        if self._updating or self._item is None:
            return
        family = self._font_family_combo.currentFont().family()
        style = self._font_style_combo.currentText()
        fmt = self._item.textFormat()
        new_font = font_from_style(family, style, fmt.size())
        fmt.setFont(new_font)
        fmt.setNamedStyle(style)
        self._apply_text_format(fmt)

    def _on_font_size_changed(self, size: float):
        if self._updating or self._item is None:
            return
        fmt = self._item.textFormat()
        fmt.setSize(size)
        self._apply_text_format(fmt)

    def _on_font_color_changed(self, color: QColor):
        if self._updating or self._item is None:
            return
        fmt = self._item.textFormat()
        fmt.setColor(color)
        self._apply_text_format(fmt)

    def _apply_text_format(self, fmt):
        self._item.setTextFormat(fmt)
        self._updating = True
        try:
            self._font_btn.setTextFormat(fmt)
        finally:
            self._updating = False

    def _on_font_changed(self):
        if self._updating or self._item is None:
            return
        fmt = self._font_btn.textFormat()
        self._item.setTextFormat(fmt)
        self._updating = True
        try:
            self._sync_font_controls(fmt)
        finally:
            self._updating = False

    def _on_halign_changed(self):
        if self._updating or self._item is None:
            return
        self._item.setHorizontalAlignment(self._halign_combo.currentData())

    def _on_valign_changed(self):
        if self._updating or self._item is None:
            return
        self._item.setVerticalAlignment(self._valign_combo.currentData())

    def _on_line_spacing_changed(self, value: float):
        if self._updating or self._item is None:
            return
        self._item.setLineSpacing(value)

    def _on_padding_changed(self, value: float):
        if self._updating or self._item is None:
            return
        self._item.setPaddingMm(value)

    def _on_multispan_changed(self):
        if self._updating or self._item is None:
            return
        self._item.setMultiSpanMode(self._multispan_combo.currentData())

    def _on_show_poly_toggled(self, checked: bool):
        self._symbol_btn.setEnabled(checked)
        if self._updating or self._item is None:
            return
        self._item.setShowPolygon(checked)

    def _on_symbol_changed(self):
        if self._updating or self._item is None:
            return
        sym = self._symbol_btn.symbol()
        if sym is not None:
            self._item.setSymbol(sym.clone())
            self._item.update()

    def _refresh_existing_shapes_combo(self):
        self._existing_shape_combo.clear()
        if self._item is None or self._item.layout() is None:
            self._copy_existing_btn.setEnabled(False)
            return
        shapes = list_pickable_layout_shapes(
            self._item.layout(), exclude_item=self._item
        )
        for idx, shp in enumerate(shapes, start=1):
            label = shp.displayName() or f"Shape {idx}"
            self._existing_shape_combo.addItem(label, shp.uuid())
        self._copy_existing_btn.setEnabled(len(shapes) > 0)

    def _on_shape_mode_changed(self):
        key = self._shape_combo.currentData()
        self._apply_shape_btn.setEnabled(key != "freehand")

    def _on_apply_shape_clicked(self):
        if self._item is None:
            return
        key = self._shape_combo.currentData()
        if key == "freehand":
            return
        scene_rect = self._item.sceneBoundingRect()
        poly = make_preset_polygon(key, scene_rect)
        if poly.count() >= 3:
            self._item.setScenePolygon(poly)

    def _on_draw_shape_clicked(self):
        if self._item is None:
            return
        view = find_layout_view(self._item.layout())
        if view is None:
            return
        key = self._shape_combo.currentData()
        if key == "freehand":
            tool = FreehandPolygonViewTool(view, self._apply_drawn_polygon)
        else:
            tool = DragShapeViewTool(view, key, self._apply_drawn_polygon)
        self._active_view_tool = tool
        view.setTool(tool)

    def _on_copy_existing_clicked(self):
        if self._item is None or self._item.layout() is None:
            return
        uuid_str = self._existing_shape_combo.currentData()
        if not uuid_str:
            return
        src = self._item.layout().itemByUuid(uuid_str)
        poly = extract_layout_item_polygon(src)
        if poly is not None and poly.count() >= 3:
            self._item.setScenePolygon(poly)

    def _on_pick_on_layout_clicked(self):
        if self._item is None:
            return
        view = find_layout_view(self._item.layout())
        if view is None:
            return
        tool = PickExistingPolygonViewTool(
            view, self._item, self._apply_drawn_polygon
        )
        self._active_view_tool = tool
        view.setTool(tool)

    def _apply_drawn_polygon(self, scene_poly):
        self._active_view_tool = None
        if self._item is not None and scene_poly is not None and scene_poly.count() >= 3:
            self._item.setScenePolygon(scene_poly)
            self._refresh_existing_shapes_combo()

    def _on_atlas_toggled(self, checked: bool):
        self._update_atlas_controls_enabled(checked)
        if self._updating or self._item is None:
            return
        self._item.setAtlasSyncEnabled(checked)

    def _on_map_changed(self, map_item):
        if self._updating or self._item is None:
            return
        uuid_str = map_item.uuid() if map_item is not None else ""
        self._item.setLinkedMapUuid(uuid_str)

    def _on_simplify_changed(self, value: float):
        if self._updating or self._item is None:
            return
        self._item.setSimplifyToleranceMm(value)

    def _on_sync_now(self):
        if self._item is not None:
            self._item.syncFromAtlas()


def create_polygon_text_gui_group() -> QgsLayoutItemGuiGroup:
    """Create the Toolbox dropdown group for all Polygon Text Label tools."""
    return QgsLayoutItemGuiGroup(
        POLYGON_TEXT_GROUP_ID,
        "Add Polygon Text Label",
        QIcon(_icon_path("icon.svg")),
    )


class PolygonTextItemGuiMetadata(QgsLayoutItemAbstractGuiMetadata):
    """Node-based polygon tracing entry in the Add Polygon Text Label dropdown."""

    def __init__(self):
        # IMPORTANT: isNodeBased=True must be passed to the C++ base constructor
        # so Print Layout Designer activates QgsLayoutViewToolAddNodeItem
        # (multi-click polygon drawing + right-click to finish).
        super().__init__(
            POLYGON_TEXT_ITEM_TYPE,
            "Polygon Text (Trace Nodes)",
            POLYGON_TEXT_GROUP_ID,
            True,
        )

    def creationIcon(self) -> QIcon:
        return QIcon(_icon_path("icon.svg"))

    def createItem(self, layout):
        return PolygonTextLayoutItem.create(layout)

    def createItemWidget(self, item):
        return PolygonTextItemWidget(item)

    def createNodeRubberBand(self, view):
        rb = QGraphicsPolygonItem()
        pen = QPen(QColor(37, 99, 235), 1.5, PEN_STYLE_DASH)
        pen.setCosmetic(True)
        rb.setPen(pen)
        rb.setBrush(QBrush(QColor(37, 99, 235, 35), BRUSH_STYLE_SOLID))
        return rb


class FreehandPolygonTextGuiMetadata(QgsLayoutItemAbstractGuiMetadata):
    """Freehand polygon drawing entry in the Add Polygon Text Label dropdown."""

    def __init__(self):
        super().__init__(
            POLYGON_TEXT_ITEM_TYPE,
            "Polygon Text (Freehand)",
            POLYGON_TEXT_GROUP_ID,
            False,
        )
        self._last_poly = QPolygonF()

    def creationIcon(self) -> QIcon:
        return QIcon(_icon_path("icon_freehand.svg"))

    def createItem(self, layout):
        return PolygonTextLayoutItem.create(layout)

    def createItemWidget(self, item):
        return PolygonTextItemWidget(item)

    def _on_rubber_band_finished(self, poly: QPolygonF):
        self._last_poly = poly

    def createRubberBand(self, view):
        return FreehandLayoutRubberBand(view, self._on_rubber_band_finished)

    def newItemAddedToLayout(self, item):
        if isinstance(item, PolygonTextLayoutItem):
            if self._last_poly.count() >= 3:
                item.setScenePolygon(self._last_poly)
                self._last_poly = QPolygonF()
            elif item.nodes().count() < 3:
                # Fallback if user single-clicked instead of dragging
                rect = item.sceneBoundingRect()
                if rect.width() < 5.0 or rect.height() < 5.0:
                    rect = QRectF(item.pos().x(), item.pos().y(), 60.0, 45.0)
                item.setScenePolygon(make_preset_polygon("ellipse", rect))


class PresetShapePolygonTextGuiMetadata(QgsLayoutItemAbstractGuiMetadata):
    """Preset shape entry (Ellipse/Circle, Star, Pentagon, Hexagon) in dropdown."""

    def __init__(self, shape_key: str, visible_name: str, icon_file: str):
        super().__init__(
            POLYGON_TEXT_ITEM_TYPE,
            visible_name,
            POLYGON_TEXT_GROUP_ID,
            False,
        )
        self._shape_key = shape_key
        self._icon_file = icon_file
        self._last_poly = QPolygonF()

    def creationIcon(self) -> QIcon:
        return QIcon(_icon_path(self._icon_file))

    def createItem(self, layout):
        return PolygonTextLayoutItem.create(layout)

    def createItemWidget(self, item):
        return PolygonTextItemWidget(item)

    def _on_rubber_band_finished(self, poly: QPolygonF):
        self._last_poly = poly

    def createRubberBand(self, view):
        return PresetShapeLayoutRubberBand(
            view, self._shape_key, self._on_rubber_band_finished
        )

    def newItemAddedToLayout(self, item):
        if isinstance(item, PolygonTextLayoutItem):
            if self._last_poly.count() >= 3:
                item.setScenePolygon(self._last_poly)
                self._last_poly = QPolygonF()
            else:
                rect = item.sceneBoundingRect()
                if rect.width() < 5.0 or rect.height() < 5.0:
                    rect = QRectF(item.pos().x(), item.pos().y(), 60.0, 60.0)
                poly = make_preset_polygon(self._shape_key, rect)
                if poly.count() >= 3:
                    item.setScenePolygon(poly)


class PickExistingPolygonTextGuiMetadata(QgsLayoutItemAbstractGuiMetadata):
    """Single-click picker entry in the Add Polygon Text Label dropdown."""

    def __init__(self):
        super().__init__(
            POLYGON_TEXT_ITEM_TYPE,
            "Polygon Text (Pick Existing Polygon)",
            POLYGON_TEXT_GROUP_ID,
            False,
        )
        self._last_pick_pt = None

    def creationIcon(self) -> QIcon:
        return QIcon(_icon_path("icon_pick.svg"))

    def createItem(self, layout):
        return PolygonTextLayoutItem.create(layout)

    def createItemWidget(self, item):
        return PolygonTextItemWidget(item)

    def _on_picked(self, pt: QPointF):
        self._last_pick_pt = pt

    def createRubberBand(self, view):
        return PickExistingLayoutRubberBand(view, self._on_picked)

    def newItemAddedToLayout(self, item):
        if not isinstance(item, PolygonTextLayoutItem):
            return
        layout = item.layout()
        pt = self._last_pick_pt
        self._last_pick_pt = None
        if layout is None or pt is None:
            return

        picked_poly = None
        for candidate in layout.items(pt):
            if candidate is item:
                continue
            if isinstance(candidate, (QgsLayoutItemPolygon, QgsLayoutItemShape)):
                picked_poly = extract_layout_item_polygon(candidate)
                if picked_poly is not None and picked_poly.count() >= 3:
                    break

        if picked_poly is not None and picked_poly.count() >= 3:
            item.setScenePolygon(picked_poly)
        else:
            # No existing polygon/shape under click — remove empty item cleanly
            layout.removeLayoutItem(item)


def create_all_polygon_text_gui_metadata():
    """Return all GUI metadata entries for the Add Polygon Text Label dropdown."""
    return [
        PolygonTextItemGuiMetadata(),
        FreehandPolygonTextGuiMetadata(),
        PresetShapePolygonTextGuiMetadata(
            "ellipse", "Polygon Text (Ellipse / Circle)", "icon_ellipse.svg"
        ),
        PresetShapePolygonTextGuiMetadata(
            "star", "Polygon Text (Star)", "icon_star.svg"
        ),
        PresetShapePolygonTextGuiMetadata(
            "pentagon", "Polygon Text (Pentagon)", "icon_pentagon.svg"
        ),
        PresetShapePolygonTextGuiMetadata(
            "hexagon", "Polygon Text (Hexagon)", "icon_hexagon.svg"
        ),
        PickExistingPolygonTextGuiMetadata(),
    ]
