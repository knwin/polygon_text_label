# Polygon Text Label — QGIS Plugin

A Print Layout plugin for **QGIS 3.40+ (3.4x)** and **QGIS 4.x (Qt6)** that adds a **Polygon Text Label** dropdown toolset. Type or paste long paragraphs that automatically wrap inside any hand-drawn, freehand, preset-shape, layout-picked, or Atlas-synced polygon boundary—ideal for cartographic descriptions that follow a country border, island, or custom shape.

## Print Layout Toolbox Tools

Click the **Add Polygon Text Label** dropdown button in the Print Layout left Toolbox (or **Add Item → Add Polygon Text Label**) to choose from 7 drawing modes:

| Icon | Tool | How to Use |
| :---: | :--- | :--- |
| ![Polygon Trace](polygon_text_label/resources/icon.svg) | **Polygon Text (Trace Nodes)** | Click vertices on the layout page to trace any custom boundary; **right-click** to finish. |
| ![Freehand](polygon_text_label/resources/icon_freehand.svg) | **Polygon Text (Freehand)** | Hold left-click and drag freely across the page; release to smooth and close the polygon. |
| ![Ellipse / Circle](polygon_text_label/resources/icon_ellipse.svg) | **Polygon Text (Ellipse / Circle)** | Click and drag an ellipse (hold `Shift` for a 1:1 circle). |
| ![Star](polygon_text_label/resources/icon_star.svg) | **Polygon Text (Star)** | Click and drag a 5-point star (hold `Shift` for 1:1 proportions). |
| ![Pentagon](polygon_text_label/resources/icon_pentagon.svg) | **Polygon Text (Pentagon)** | Click and drag a regular pentagon (hold `Shift` for 1:1 proportions). |
| ![Hexagon](polygon_text_label/resources/icon_hexagon.svg) | **Polygon Text (Hexagon)** | Click and drag a regular hexagon (hold `Shift` for 1:1; press `R` or hold `Alt` while dragging to toggle **Flat-top** / **Pointy-top**). |
| ![Pick Existing Polygon](polygon_text_label/resources/icon_pick.svg) | **Polygon Text (Pick Existing Polygon)** | Single-click any existing polygon or shape (`Rectangle`, `Triangle`, `Ellipse`) on the layout page to copy its exact boundary. |

## Features

- **Conservative Polygon Text Wrapping**: Uses 3-line band scanline slicing with configurable inner padding (mm) so ascenders and descenders stay cleanly inside sloped or concave borders.
- **Direct Typography Controls + Full `QgsTextFormat`**: Inline **Font**, **Style**, **Size**, and **Color** controls right in **Appearance & Wrapping**, synced bidirectionally with **Advanced format** (`QgsFontButton`) for text buffers/halos, drop shadows, and spacing.
- **Justified & Shape-Aware Alignment**: Supports **Justify** (hugs both left and right polygon edges), Left, Center, Right, shape-aware Vertical Alignment (Top / Middle / Bottom), and configurable line spacing.
- **Concave Row Modes**: Choose between **Widest span per line** (smooth top-to-bottom reading) or **Fill all spans** (fills split peninsulas/arms on the same row).
- **Reshape Anytime**: Switch shapes in-place from **Polygon Boundary** (**Draw on Layout**, **Apply to Box**, **Copy / Pick on Layout**) or tweak individual vertices anytime with QGIS's built-in **Edit Nodes Item** tool.
- **QGIS Expressions**: Full `[% ... %]` expression support (including Atlas fields and layout variables) with an integrated **Insert or Edit an Expression…** button.
- **Optional Dynamic Atlas Sync**: Link the item to a Layout Map item to automatically project the current Atlas feature's boundary onto the layout page as the text-wrapping polygon.
- **Cross-Version Compatible**: Built on `qgis.PyQt` and scoped-enum shims for seamless compatibility across **QGIS 3.4x (Qt5/Qt6)** and **QGIS 4.x (Qt6)**.

## Installation

1. Copy (or symlink) the `polygon_text_label` folder into your QGIS profile's plugins directory:
   - **Windows**: `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\polygon_text_label` (or `QGIS4` for QGIS 4.x if using a separate profile path)
   - **Linux**: `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/polygon_text_label`
   - **macOS**: `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/polygon_text_label`
2. Restart QGIS and enable **Polygon Text Label** in **Plugins → Manage and Install Plugins…**.

## Usage

1. Open a **Print Layout** (`Project → New Print Layout`).
2. Click the **Add Polygon Text Label** dropdown in the left Toolbox (or **Add Item → Add Polygon Text Label**) and pick any of the 7 drawing modes above.
3. Draw or pick your boundary on the page.
4. In the **Item Properties** panel:
   - Enter or paste your paragraph text (use **Insert or Edit an Expression…** for dynamic values).
   - Adjust **Font**, **Style**, **Size**, **Color**, alignment (**Justify** recommended for country shapes), **Line spacing**, and **Inner padding**, or open **Advanced format** for halos and shadows.
   - Uncheck **Show polygon fill & outline** when you want pure shaped text without a visible border.
   - Optionally expand **Dynamic Atlas Sync** to automatically follow the active Atlas feature in a linked Map item.
5. Select QGIS's **Edit Nodes Item** tool anytime to drag, add, or delete polygon vertices—the text re-wraps live.

## Running Tests

```powershell
# QGIS 4.4 (Qt6)
& "C:\Program Files\QGIS 4.4.0\bin\python-qgis.bat" -m unittest discover -s tests -v

# QGIS 3.x (Qt5)
& "C:\Program Files\QGIS 3.28.14\bin\python-qgis-ltr.bat" -m unittest discover -s tests -v
```
## Authors
Kyaw Naing Win, Gemini AI (Neon)
