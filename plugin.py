# -*- coding: utf-8 -*-
"""Main plugin class registering the Polygon Text Label layout item and dropdown group."""

from qgis.core import QgsApplication
from qgis.gui import QgsGui

from .compat import POLYGON_TEXT_ITEM_TYPE
from .layout_item import PolygonTextItemMetadata
from .layout_item_widget import (
    POLYGON_TEXT_GROUP_ID,
    create_all_polygon_text_gui_metadata,
    create_polygon_text_gui_group,
)


class PolygonTextLabelPlugin:
    """QGIS plugin that registers Polygon Text Label and its Toolbox dropdown group."""

    def __init__(self, iface):
        self.iface = iface
        self._item_metadata = None
        self._gui_metadata_list = []
        self._registered_core = False
        self._registered_group = False

    def initGui(self):
        """Register core metadata, Toolbox dropdown group, and all shape GUI metadata."""
        item_registry = QgsApplication.layoutItemRegistry()
        if item_registry.itemMetadata(POLYGON_TEXT_ITEM_TYPE) is None:
            self._item_metadata = PolygonTextItemMetadata()
            self._registered_core = item_registry.addLayoutItemType(
                self._item_metadata
            )

        gui_registry = QgsGui.layoutItemGuiRegistry()
        self._registered_group = gui_registry.addItemGroup(
            create_polygon_text_gui_group()
        )

        # Avoid duplicate registration if already present
        if gui_registry.metadataIdForItemType(POLYGON_TEXT_ITEM_TYPE) < 0:
            self._gui_metadata_list = create_all_polygon_text_gui_metadata()
            for meta in self._gui_metadata_list:
                gui_registry.addLayoutItemGuiMetadata(meta)

    def unload(self):
        """Unregister all GUI metadata entries, dropdown group, and core metadata."""
        gui_registry = QgsGui.layoutItemGuiRegistry()
        if hasattr(gui_registry, "removeLayoutItemGuiMetadata"):
            for meta in list(self._gui_metadata_list):
                gui_registry.removeLayoutItemGuiMetadata(meta)
        self._gui_metadata_list = []

        if self._registered_group and hasattr(gui_registry, "removeItemGroup"):
            gui_registry.removeItemGroup(POLYGON_TEXT_GROUP_ID)
            self._registered_group = False

        if self._registered_core and self._item_metadata is not None:
            item_registry = QgsApplication.layoutItemRegistry()
            if hasattr(item_registry, "removeLayoutItemType"):
                item_registry.removeLayoutItemType(self._item_metadata)
            self._registered_core = False
            self._item_metadata = None
