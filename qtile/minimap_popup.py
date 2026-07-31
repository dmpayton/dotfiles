from __future__ import annotations

from dataclasses import dataclass

from scrolling import Scrolling


@dataclass
class RowGeometry:
    """One Scrolling row's render data for the minimap.

    segments: (width_fraction, is_focused_column) per column, in order.
    is_active_row: whether this is the layout's currently active row.
    viewport: (start_fraction, end_fraction) of this row's total column
        width that's currently visible on the real screen -- only ever
        set on the active row, and only when it has columns and the
        layout has been configured against a real screen at least once.
    """
    segments: list[tuple[float, bool]]
    is_active_row: bool
    viewport: tuple[float, float] | None


def build_minimap_geometry(layout: Scrolling) -> list[RowGeometry]:
    """Pure function: derive per-row column-width fractions, which
    column is focused, and (for the active row only) the visible
    viewport span, from a Scrolling layout's current state. Touches no
    qtile_extras/X APIs, so it's fully unit-testable."""
    result: list[RowGeometry] = []
    for i, row in enumerate(layout.rows):
        segments = [(col.width_fraction, col is row.active_column) for col in row.columns]
        is_active = i == layout.active_row_index

        viewport = None
        if is_active and row.columns and layout._screen_rect is not None:
            screen_width = layout._screen_rect.width
            total_px = sum(c.pixel_width(screen_width) for c in row.columns)
            if total_px > 0:
                start = max(0.0, row.x_offset / total_px)
                end = min(1.0, (row.x_offset + screen_width) / total_px)
                viewport = (start, end)

        result.append(RowGeometry(segments=segments, is_active_row=is_active, viewport=viewport))
    return result
