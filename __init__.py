# -*- coding: utf-8 -*-
"""Polygon Text Label — QGIS Print Layout plugin."""


def classFactory(iface):
    """Load PolygonTextLabelPlugin class from plugin.py."""
    from .plugin import PolygonTextLabelPlugin

    return PolygonTextLabelPlugin(iface)
