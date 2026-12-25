# -*- coding: utf-8 -*-
"""Polygon scanline slicing and word-wrapping engine.

This module is decoupled from QPainter so it can be unit-tested independently
and reused cleanly across QGIS 3.4x (Qt5/Qt6) and QGIS 4.x (Qt6).
"""

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtGui import QPolygonF
from qgis.core import QgsGeometry, QgsWkbTypes


Point2D = Tuple[float, float]
Ring2D = List[Point2D]
# Each polygon part is (exterior_ring, [hole_ring, ...])
PolygonPart = Tuple[Ring2D, List[Ring2D]]
Interval = Tuple[float, float]


@dataclass
class PlacedLine:
    """A single line of words placed inside a horizontal polygon span."""

    x0: float
    x1: float
    y: float
    words: List[str] = field(default_factory=list)
    word_widths: List[float] = field(default_factory=list)
    is_paragraph_end: bool = False

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def text(self) -> str:
        return " ".join(self.words)


@dataclass
class WrapResult:
    """Result of wrapping text inside a polygon."""

    lines: List[PlacedLine] = field(default_factory=list)
    has_overflow: bool = False
    content_top: float = 0.0
    content_bottom: float = 0.0


def _clean_ring(pts: Sequence[Point2D]) -> Ring2D:
    """Return an open list of (x, y) tuples (dropping duplicate closing point)."""
    ring = [(float(p[0]), float(p[1])) for p in pts]
    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring = ring[:-1]
    return ring


def extract_polygon_parts(
    polygon_or_geom, padding_mm: float = 0.0
) -> List[PolygonPart]:
    """Convert a QPolygonF, QgsGeometry, or ring list into inset PolygonParts.

    Uses QgsGeometry.buffer(-padding_mm, 8) when padding_mm > 0 to cleanly
    shrink concave boundaries and handle narrow necks.
    """
    if polygon_or_geom is None:
        return []

    if isinstance(polygon_or_geom, QPolygonF):
        if polygon_or_geom.count() < 3:
            return []
        closed = QPolygonF(polygon_or_geom)
        if closed.first() != closed.last():
            closed.append(closed.first())
        geom = QgsGeometry.fromQPolygonF(closed)
    elif isinstance(polygon_or_geom, QgsGeometry):
        geom = QgsGeometry(polygon_or_geom)
    else:
        # Assume already a list of PolygonPart tuples (useful for pure-Python tests)
        return list(polygon_or_geom)

    if geom.isEmpty():
        return []

    if not geom.isGeosValid():
        geom = geom.makeValid()
        if geom.isEmpty():
            return []

    if padding_mm > 0.0:
        geom = geom.buffer(-float(padding_mm), 8)
        if geom.isEmpty():
            return []

    parts: List[PolygonPart] = []
    if geom.isMultipart():
        multi = geom.asMultiPolygon()
        for poly in multi:
            if not poly or len(poly[0]) < 3:
                continue
            ext = _clean_ring([(pt.x(), pt.y()) for pt in poly[0]])
            holes = [
                _clean_ring([(pt.x(), pt.y()) for pt in hole])
                for hole in poly[1:]
                if len(hole) >= 3
            ]
            if len(ext) >= 3:
                parts.append((ext, holes))
    else:
        wkb_type = QgsWkbTypes.geometryType(geom.wkbType())
        if wkb_type != QgsWkbTypes.PolygonGeometry:
            return []
        poly = geom.asPolygon()
        if poly and len(poly[0]) >= 3:
            ext = _clean_ring([(pt.x(), pt.y()) for pt in poly[0]])
            holes = [
                _clean_ring([(pt.x(), pt.y()) for pt in hole])
                for hole in poly[1:]
                if len(hole) >= 3
            ]
            if len(ext) >= 3:
                parts.append((ext, holes))

    return parts


def _scanline_ring_intervals(ring: Ring2D, y: float) -> List[Interval]:
    """Return sorted horizontal [x0, x1] intervals where scanline y intersects ring."""
    n = len(ring)
    if n < 3:
        return []

    xs: List[float] = []
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        # Half-open rule avoids double-counting shared vertices on y
        if (y1 <= y < y2) or (y2 <= y < y1):
            t = (y - y1) / (y2 - y1)
            xs.append(x1 + t * (x2 - x1))

    if len(xs) < 2:
        return []

    xs.sort()
    intervals: List[Interval] = []
    for i in range(0, len(xs) - 1, 2):
        if xs[i + 1] > xs[i]:
            intervals.append((xs[i], xs[i + 1]))
    return intervals


def _union_intervals(intervals: List[Interval]) -> List[Interval]:
    """Merge overlapping or adjacent 1D intervals."""
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda iv: iv[0])
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _subtract_intervals(
    base: List[Interval], holes: List[Interval]
) -> List[Interval]:
    """Subtract 1D hole intervals from sorted base intervals."""
    if not base or not holes:
        return base
    result = list(base)
    for h0, h1 in holes:
        next_res: List[Interval] = []
        for b0, b1 in result:
            if h1 <= b0 or h0 >= b1:
                next_res.append((b0, b1))
            else:
                if h0 > b0:
                    next_res.append((b0, h0))
                if h1 < b1:
                    next_res.append((h1, b1))
        result = next_res
        if not result:
            break
    return result


def _intersect_intervals(
    a: List[Interval], b: List[Interval]
) -> List[Interval]:
    """Return 1D intersection of two sorted, non-overlapping interval lists."""
    res: List[Interval] = []
    i = 0
    j = 0
    while i < len(a) and j < len(b):
        start = max(a[i][0], b[j][0])
        end = min(a[i][1], b[j][1])
        if end > start:
            res.append((start, end))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return res


def scanline_polygon_intervals(
    parts: List[PolygonPart], y: float
) -> List[Interval]:
    """Compute union of exterior-minus-holes intervals at horizontal line y."""
    all_ivs: List[Interval] = []
    for ext, holes in parts:
        ext_ivs = _scanline_ring_intervals(ext, y)
        if not ext_ivs:
            continue
        if holes:
            hole_ivs: List[Interval] = []
            for h in holes:
                hole_ivs.extend(_scanline_ring_intervals(h, y))
            if hole_ivs:
                ext_ivs = _subtract_intervals(
                    ext_ivs, _union_intervals(hole_ivs)
                )
        all_ivs.extend(ext_ivs)
    return _union_intervals(all_ivs)


def band_intervals(
    parts: List[PolygonPart],
    y: float,
    line_height: float,
    multi_span_mode: str = "widest",
    min_span_width: float = 0.5,
) -> List[Interval]:
    """Compute safe horizontal spans across a text line band [y, y + line_height].

    Samples 3 scanlines (15%, 50%, 85% of line height) and intersects them so
    ascenders and descenders stay cleanly inside sloped polygon edges.
    """
    ivs = scanline_polygon_intervals(parts, y + 0.15 * line_height)
    if not ivs:
        return []
    ivs = _intersect_intervals(
        ivs, scanline_polygon_intervals(parts, y + 0.50 * line_height)
    )
    if not ivs:
        return []
    ivs = _intersect_intervals(
        ivs, scanline_polygon_intervals(parts, y + 0.85 * line_height)
    )
    ivs = [(x0, x1) for (x0, x1) in ivs if (x1 - x0) >= min_span_width]
    if not ivs:
        return []

    if multi_span_mode == "widest" and len(ivs) > 1:
        widest = max(ivs, key=lambda iv: iv[1] - iv[0])
        return [widest]
    return ivs


def _parts_bounds(parts: List[PolygonPart]) -> Tuple[float, float, float, float]:
    """Return (min_x, min_y, max_x, max_y) across all exterior rings."""
    min_x = float("inf")
    min_y = float("inf")
    max_x = float("-inf")
    max_y = float("-inf")
    for ext, _ in parts:
        for x, y in ext:
            if x < min_x:
                min_x = x
            if y < min_y:
                min_y = y
            if x > max_x:
                max_x = x
            if y > max_y:
                max_y = y
    return min_x, min_y, max_x, max_y


def _generate_spans(
    parts: List[PolygonPart],
    start_y: float,
    max_y: float,
    line_height: float,
    line_step: float,
    multi_span_mode: str,
    min_span_width: float,
) -> List[Tuple[float, float, float]]:
    """Generate ordered (y, x0, x1) spans from start_y down to max_y."""
    spans: List[Tuple[float, float, float]] = []
    y = start_y
    # Guard against degenerate zero/negative step
    if line_step <= 1e-6 or line_height <= 1e-6:
        return spans
    max_rows = 2000
    row_count = 0
    while y + line_height <= max_y + 1e-6 and row_count < max_rows:
        row_ivs = band_intervals(
            parts, y, line_height, multi_span_mode, min_span_width
        )
        for x0, x1 in row_ivs:
            spans.append((y, x0, x1))
        y += line_step
        row_count += 1
    return spans


def _flow_paragraphs(
    paragraphs: List[List[str]],
    spans: List[Tuple[float, float, float]],
    measure_cached: Callable[[str], float],
    space_width: float,
    line_height: float,
) -> WrapResult:
    """Flow tokenized paragraphs into precomputed (y, x0, x1) spans."""
    if not paragraphs:
        return WrapResult()

    has_any_text = any(bool(p) for p in paragraphs)
    if not spans:
        return WrapResult(lines=[], has_overflow=has_any_text)

    # Precompute suffix maximum span width so we know when a long word must break
    n_spans = len(spans)
    suffix_max_w = [0.0] * n_spans
    running_max = 0.0
    for idx in range(n_spans - 1, -1, -1):
        w = spans[idx][2] - spans[idx][1]
        if w > running_max:
            running_max = w
        suffix_max_w[idx] = running_max

    placed: List[PlacedLine] = []
    span_idx = 0
    overflow = False

    def advance_to_next_row(cur_idx: int) -> int:
        if cur_idx >= n_spans:
            return n_spans
        cur_y = spans[cur_idx][0]
        nxt = cur_idx + 1
        while nxt < n_spans and abs(spans[nxt][0] - cur_y) < 1e-6:
            nxt += 1
        return nxt

    for p_idx, words in enumerate(paragraphs):
        if not words:
            # Blank line: skip one visual row (only if we already placed something)
            if placed and span_idx < n_spans:
                span_idx = advance_to_next_row(span_idx)
            continue

        word_queue = list(words)
        w_pos = 0

        while w_pos < len(word_queue):
            if span_idx >= n_spans:
                overflow = True
                break

            y, x0, x1 = spans[span_idx]
            span_w = x1 - x0
            line_words: List[str] = []
            line_widths: List[float] = []
            used_w = 0.0

            while w_pos < len(word_queue):
                word = word_queue[w_pos]
                w_width = measure_cached(word)

                if not line_words:
                    if w_width <= span_w + 1e-6:
                        line_words.append(word)
                        line_widths.append(w_width)
                        used_w = w_width
                        w_pos += 1
                    else:
                        # Word doesn't fit in this empty span.
                        # If a later span is wide enough, skip this narrow span.
                        if (
                            span_idx + 1 < n_spans
                            and suffix_max_w[span_idx + 1] >= w_width
                        ):
                            break
                        # Otherwise break the long word by characters to fit span_w
                        cut = _fit_prefix_chars(word, span_w, measure_cached)
                        if cut <= 0:
                            # Span is narrower than a single character; skip it
                            break
                        head = word[:cut]
                        tail = word[cut:]
                        line_words.append(head)
                        line_widths.append(measure_cached(head))
                        word_queue[w_pos] = tail
                        break
                else:
                    candidate_w = used_w + space_width + w_width
                    if candidate_w <= span_w + 1e-6:
                        line_words.append(word)
                        line_widths.append(w_width)
                        used_w = candidate_w
                        w_pos += 1
                    else:
                        break

            if line_words:
                is_para_end = w_pos >= len(word_queue)
                placed.append(
                    PlacedLine(
                        x0=x0,
                        x1=x1,
                        y=y,
                        words=line_words,
                        word_widths=line_widths,
                        is_paragraph_end=is_para_end,
                    )
                )
                if is_para_end and p_idx < len(paragraphs) - 1:
                    # Next paragraph always starts on a new visual row
                    span_idx = advance_to_next_row(span_idx)
                else:
                    span_idx += 1
            else:
                span_idx += 1

        if overflow:
            break

    content_top = placed[0].y if placed else 0.0
    content_bottom = (placed[-1].y + line_height) if placed else 0.0
    return WrapResult(
        lines=placed,
        has_overflow=overflow,
        content_top=content_top,
        content_bottom=content_bottom,
    )


def _fit_prefix_chars(
    word: str, max_width: float, measure_cached: Callable[[str], float]
) -> int:
    """Return max prefix length of word whose width <= max_width."""
    lo, hi = 1, len(word)
    best = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        if measure_cached(word[:mid]) <= max_width + 1e-6:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def wrap_text_in_polygon(
    polygon_or_geom,
    text: str,
    measure_width: Callable[[str], float],
    line_height_mm: float,
    line_spacing: float = 1.15,
    padding_mm: float = 2.0,
    multi_span_mode: str = "widest",
    v_alignment: str = "top",
    space_width_mm: Optional[float] = None,
) -> WrapResult:
    """Wrap multi-paragraph text inside a polygon boundary.

    Parameters
    ----------
    polygon_or_geom : QPolygonF | QgsGeometry | List[PolygonPart]
        Polygon geometry in item-local mm coordinates.
    text : str
        Text content to wrap (explicit newlines start new paragraphs).
    measure_width : Callable[[str], float]
        Function returning width in mm of a given string.
    line_height_mm : float
        Height of a single line of text in mm.
    line_spacing : float
        Multiplier applied to line_height_mm to get baseline-to-baseline step.
    padding_mm : float
        Inner margin/buffer (mm) inset from the polygon boundary.
    multi_span_mode : str
        ``"widest"`` (default) uses the widest span per row; ``"all"`` fills
        all spans left-to-right on each row.
    v_alignment : str
        ``"top"``, ``"middle"``, or ``"bottom"``.
    space_width_mm : Optional[float]
        Explicit space width in mm; if omitted, computed via ``measure_width``.
    """
    if not text or not text.strip():
        return WrapResult()

    parts = extract_polygon_parts(polygon_or_geom, padding_mm=padding_mm)
    if not parts:
        return WrapResult(lines=[], has_overflow=True)

    if line_height_mm <= 0.0:
        return WrapResult(lines=[], has_overflow=True)

    line_step = max(line_height_mm * max(line_spacing, 0.5), 0.1)

    # Memoize width measurements across passes (crucial for fast v_alignment)
    width_cache = {}

    def measure_cached(s: str) -> float:
        w = width_cache.get(s)
        if w is None:
            w = float(measure_width(s))
            width_cache[s] = w
        return w

    if space_width_mm is None:
        # Robust space width calculation even if renderer trims trailing spaces
        sp = measure_cached("a b") - measure_cached("a") - measure_cached("b")
        if sp <= 0.0:
            sp = measure_cached(" ")
        if sp <= 0.0:
            sp = line_height_mm * 0.28
        space_width_mm = sp

    # Tokenize paragraphs (normalize CRLF -> LF)
    raw_paras = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    paragraphs = [p.split() for p in raw_paras]

    _, min_y, _, max_y = _parts_bounds(parts)
    min_span_w = max(space_width_mm, 0.5)

    def run_from(start_y: float) -> WrapResult:
        spans = _generate_spans(
            parts,
            start_y=start_y,
            max_y=max_y,
            line_height=line_height_mm,
            line_step=line_step,
            multi_span_mode=multi_span_mode,
            min_span_width=min_span_w,
        )
        return _flow_paragraphs(
            paragraphs, spans, measure_cached, space_width_mm, line_height_mm
        )

    top_result = run_from(min_y)
    if (
        v_alignment == "top"
        or top_result.has_overflow
        or not top_result.lines
    ):
        return top_result

    # Shape-aware vertical alignment: find maximum offset that still fits
    total_h = max_y - min_y
    lo = 0.0
    hi = max(0.0, total_h - line_height_mm)
    best_offset = 0.0
    best_bottom_result = top_result

    for _ in range(7):
        mid = 0.5 * (lo + hi)
        res = run_from(min_y + mid)
        if not res.has_overflow and res.lines:
            best_offset = mid
            best_bottom_result = res
            lo = mid
        else:
            hi = mid

    if v_alignment == "bottom":
        return best_bottom_result

    # "middle": aim for half of best_offset, then verify no overflow
    mid_offset = 0.5 * best_offset
    mid_result = run_from(min_y + mid_offset)
    if not mid_result.has_overflow and mid_result.lines:
        return mid_result

    # Fallback: binary search downward from mid_offset if polygon narrows in middle
    lo_m, hi_m = 0.0, mid_offset
    chosen = top_result
    for _ in range(5):
        cand = 0.5 * (lo_m + hi_m)
        res = run_from(min_y + cand)
        if not res.has_overflow and res.lines:
            chosen = res
            lo_m = cand
        else:
            hi_m = cand
    return chosen
