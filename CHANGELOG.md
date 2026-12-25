# Changelog

All notable changes to **Polygon Text Label** are documented in this file.

## [1.0.0] - 2026-12-21

### Added
- Native **Add Polygon Text Label** Print Layout Toolbox dropdown group with 7 drawing modes:
  - **Trace Nodes** (click vertices, right-click to finish, editable with QGIS's Edit Nodes Item tool)
  - **Freehand** (click & drag with live polygon trace rubber band and automatic smoothing)
  - **Ellipse / Circle** (click & drag with live ellipse rubber band; hold `Shift` for 1:1 circle)
  - **Star (5-point)**, **Pentagon**, and **Hexagon** (click & drag with live shape rubber bands)
  - **Pick Existing Polygon** (single-click any existing polygon or shape on the layout to copy its boundary)
- Conservative 3-line band scanline polygon text-wrapping engine with inner padding, concave row modes (`Widest span per line` / `Fill all spans`), justified alignment, and shape-aware vertical alignment (`Top`, `Middle`, `Bottom`).
- Direct inline **Font**, **Style**, **Size**, and **Color** controls synced bidirectionally with `QgsFontButton` (**Advanced format**) for text buffers/halos, drop shadows, and spacing.
- QGIS `[% ... %]` expression evaluation with integrated Expression Builder dialog.
- Optional **Dynamic Atlas Sync** to project the active Atlas feature onto the layout page via a linked Map item.
- Cross-version compatibility for **QGIS 3.40+ (3.4x)** and **QGIS 4.x (Qt6)** using `qgis.PyQt` and scoped-enum shims.
