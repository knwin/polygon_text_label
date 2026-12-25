# -*- coding: utf-8 -*-
"""Cross-version compatibility helpers for QGIS 3.4x (Qt5/Qt6) and QGIS 4.x (Qt6)."""

from qgis.PyQt.QtCore import QEvent, Qt
from qgis.PyQt.QtGui import QFont, QFontDatabase
from qgis.core import Qgis, QgsLayoutItemRegistry, QgsLayoutItemShape, QgsUnitTypes


def _resolve_enum(owner, scoped_name, member_name, legacy_name=None):
    """Resolve an enum member across PyQt5/PyQt6 and QGIS 3.4x/4.x."""
    scoped = getattr(owner, scoped_name, None)
    if scoped is not None and hasattr(scoped, member_name):
        return getattr(scoped, member_name)
    if hasattr(owner, member_name):
        return getattr(owner, member_name)
    if legacy_name and hasattr(owner, legacy_name):
        return getattr(owner, legacy_name)
    raise AttributeError(
        f"Could not resolve {owner}.{scoped_name}.{member_name}"
    )


# Layout item registry item types
PLUGIN_ITEM_TYPE_BASE = int(
    _resolve_enum(QgsLayoutItemRegistry, "ItemType", "PluginItem")
)
POLYGON_TEXT_ITEM_TYPE = PLUGIN_ITEM_TYPE_BASE + 7421

LAYOUT_MAP_ITEM_TYPE = _resolve_enum(
    QgsLayoutItemRegistry, "ItemType", "LayoutMap"
)

# Layout units (mm)
try:
    LAYOUT_MILLIMETERS = Qgis.LayoutUnit.Millimeters
except AttributeError:
    LAYOUT_MILLIMETERS = QgsUnitTypes.LayoutMillimeters

# Text horizontal alignment
TEXT_HALIGN_LEFT = _resolve_enum(Qgis, "TextHorizontalAlignment", "Left")
TEXT_HALIGN_CENTER = _resolve_enum(Qgis, "TextHorizontalAlignment", "Center")
TEXT_HALIGN_RIGHT = _resolve_enum(Qgis, "TextHorizontalAlignment", "Right")
TEXT_HALIGN_JUSTIFY = _resolve_enum(Qgis, "TextHorizontalAlignment", "Justify")

# Text vertical alignment
TEXT_VALIGN_TOP = _resolve_enum(Qgis, "TextVerticalAlignment", "Top")
TEXT_VALIGN_MIDDLE = _resolve_enum(
    Qgis, "TextVerticalAlignment", "VerticalCenter"
)
TEXT_VALIGN_BOTTOM = _resolve_enum(Qgis, "TextVerticalAlignment", "Bottom")

# Text layout mode
TEXT_MODE_RECTANGLE = _resolve_enum(Qgis, "TextLayoutMode", "Rectangle")
TEXT_MODE_POINT = _resolve_enum(Qgis, "TextLayoutMode", "Point")

# Qt enums (PyQt5 & PyQt6 safe)
PEN_STYLE_SOLID = _resolve_enum(Qt, "PenStyle", "SolidLine")
PEN_STYLE_DASH = _resolve_enum(Qt, "PenStyle", "DashLine")
PEN_STYLE_NO = _resolve_enum(Qt, "PenStyle", "NoPen")

BRUSH_STYLE_NO = _resolve_enum(Qt, "BrushStyle", "NoBrush")
BRUSH_STYLE_SOLID = _resolve_enum(Qt, "BrushStyle", "SolidPattern")

ALIGN_LEFT = _resolve_enum(Qt, "AlignmentFlag", "AlignLeft")
ALIGN_CENTER = _resolve_enum(Qt, "AlignmentFlag", "AlignCenter")
ALIGN_RIGHT = _resolve_enum(Qt, "AlignmentFlag", "AlignRight")
ALIGN_VCENTER = _resolve_enum(Qt, "AlignmentFlag", "AlignVCenter")

# Cursor, mouse button, key, modifier enums (PyQt5 & PyQt6 safe)
CURSOR_CROSS = _resolve_enum(Qt, "CursorShape", "CrossCursor")
CURSOR_POINTING = _resolve_enum(Qt, "CursorShape", "PointingHandCursor")
MOUSE_LEFT = _resolve_enum(Qt, "MouseButton", "LeftButton")
KEY_ESCAPE = _resolve_enum(Qt, "Key", "Key_Escape")
KEY_R = _resolve_enum(Qt, "Key", "Key_R")
MOD_SHIFT = _resolve_enum(Qt, "KeyboardModifier", "ShiftModifier")
MOD_ALT = _resolve_enum(Qt, "KeyboardModifier", "AltModifier")
EVENT_KEY_PRESS = _resolve_enum(QEvent, "Type", "KeyPress")

# QgsLayoutItemShape.Shape enums
SHAPE_RECTANGLE = _resolve_enum(QgsLayoutItemShape, "Shape", "Rectangle")
SHAPE_TRIANGLE = _resolve_enum(QgsLayoutItemShape, "Shape", "Triangle")
SHAPE_ELLIPSE = _resolve_enum(QgsLayoutItemShape, "Shape", "Ellipse")

# Text renderer flags (optional empty flags)
def empty_text_renderer_flags():
    """Return an empty Qgis.TextRendererFlags value across 3.4x and 4.x."""
    if hasattr(Qgis, "TextRendererFlags"):
        return Qgis.TextRendererFlags()
    return Qgis.TextRendererFlag(0)


# Render context flag for preview check
def is_preview_render(layout_render_context):
    """Return True if the layout render context is an interactive canvas preview."""
    if layout_render_context is None:
        return True
    try:
        return bool(layout_render_context.isPreviewRender())
    except (AttributeError, RuntimeError, TypeError):
        return True


def dialog_accepted(dialog):
    """Execute a QDialog and return True if accepted (Qt5 exec_ / Qt6 exec)."""
    exec_fn = getattr(dialog, "exec", None) or getattr(dialog, "exec_")
    result = exec_fn()
    accepted_val = _resolve_enum(dialog, "DialogCode", "Accepted")
    return result == accepted_val


def font_families():
    """Return all installed font family names (Qt5 & Qt6 safe)."""
    try:
        fams = QFontDatabase.families()
    except TypeError:
        fams = QFontDatabase().families()
    return list(fams) if fams else []


def font_styles(family: str):
    """Return available style names for a font family (Qt5 & Qt6 safe)."""
    try:
        styles = QFontDatabase.styles(family)
    except TypeError:
        styles = QFontDatabase().styles(family)
    return list(styles) if styles else ["Regular"]


def default_font_family_and_style():
    """Pick a real installed multi-style font family and its default style."""
    installed = set(font_families())
    preferred = (
        "Segoe UI",
        "Arial",
        "DejaVu Sans",
        "Liberation Sans",
        "Noto Sans",
        "Helvetica",
    )
    chosen_family = None
    for cand in preferred:
        if cand in installed:
            chosen_family = cand
            break
    if chosen_family is None and installed:
        chosen_family = sorted(installed)[0]
    if chosen_family is None:
        return "Arial", "Regular"

    styles = font_styles(chosen_family)
    chosen_style = styles[0]
    for pref_style in ("Regular", "Normal", "Book"):
        if pref_style in styles:
            chosen_style = pref_style
            break
    return chosen_family, chosen_style


def font_from_style(family: str, style: str, point_size: int = 10) -> QFont:
    """Create a QFont for the given family, style, and point size (Qt5 & Qt6 safe)."""
    pt = max(1, int(round(point_size)))
    try:
        return QFontDatabase.font(family, style, pt)
    except TypeError:
        return QFontDatabase().font(family, style, pt)


def font_style_string(font: QFont) -> str:
    """Return the style string (e.g. 'Bold Italic') for a QFont (Qt5 & Qt6 safe)."""
    try:
        s = QFontDatabase.styleString(font)
    except TypeError:
        s = QFontDatabase().styleString(font)
    return s or "Regular"
