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


from libqtile import hook
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText

from variables import theme

POPUP_WIDTH = 230
MARGIN = 15
X_OFFSET = -9
Y_OFFSET = 47

# Grid resolution used for proportional column-width placement -- a
# PopupGridLayout control's position/size is always expressed in whole
# grid columns, so a finer grid gives closer approximations of real
# width_fraction values. 100 columns on a ~200px-wide popup body is
# already sub-2px precision, more than enough for a "rough width" view.
TOTAL_COLS = 100

# Each Scrolling row gets ROWS_PER_BAND grid *rows* stacked vertically:
# the column-width track occupies the first 2, the viewport indicator
# (only drawn on the active row, when it has columns) occupies the
# last 1 -- giving the indicator 1/3 the height of the track.
ROWS_PER_BAND = 3
BAND_HEIGHT = 18  # pixels per Scrolling row (track + indicator together)

EMPTY_ROW_COLOR = theme['disabled'] + '55'  # low-opacity via 8-digit hex alpha


def _fractions_to_spans(fractions: list[float], total_cols: int) -> list[tuple[int, int]]:
    """Convert width fractions to (col_offset, col_span) pairs that sum
    exactly to total_cols. Rounds the running cumulative sum at each
    boundary (rather than rounding each fraction independently) so
    per-segment rounding error can't leave gaps or overlaps between
    adjacent segments."""
    spans = []
    cumulative = 0.0
    prev_col = 0
    for frac in fractions:
        cumulative += frac
        next_col = round(cumulative * total_cols)
        spans.append((prev_col, next_col - prev_col))
        prev_col = next_col
    return spans


def _build_popup(qtile, layout: Scrolling) -> PopupGridLayout:
    """Build a popup showing every row of `layout`. Rebuilt from scratch
    on every change rather than redrawn in place -- qtile_extras popups
    can't reflow after they're shown, the same constraint the calendar
    popup's month-paging hit (see calendar_popup._build_popup)."""
    geometry = build_minimap_geometry(layout)
    total_rows = max(1, len(geometry))
    popup_height = 2 * MARGIN + total_rows * BAND_HEIGHT

    controls = []
    for i, row_geo in enumerate(geometry):
        band_row = i * ROWS_PER_BAND

        if not row_geo.segments:
            controls.append(PopupText(
                text='',
                name=f'row{i}_empty',
                row=band_row, row_span=2, col=0, col_span=TOTAL_COLS,
                background=EMPTY_ROW_COLOR,
            ))
            continue

        fractions = [frac for frac, _ in row_geo.segments]
        spans = _fractions_to_spans(fractions, TOTAL_COLS)
        for j, ((_frac, is_focused), (col_offset, col_span)) in enumerate(zip(row_geo.segments, spans)):
            color = theme['foreground'] if is_focused else theme['disabled']
            controls.append(PopupText(
                text='',
                name=f'row{i}_col{j}',
                row=band_row, row_span=2, col=col_offset, col_span=max(1, col_span),
                background=color,
            ))

        if row_geo.viewport is not None:
            start, end = row_geo.viewport
            v_offset = round(start * TOTAL_COLS)
            v_span = max(1, round((end - start) * TOTAL_COLS))
            controls.append(PopupText(
                text='',
                name=f'row{i}_viewport',
                row=band_row + 2, row_span=1, col=v_offset, col_span=v_span,
                background=theme['urgent'],
            ))

    return PopupGridLayout(
        qtile,
        rows=total_rows * ROWS_PER_BAND,
        cols=TOTAL_COLS,
        width=POPUP_WIDTH,
        height=popup_height,
        margin=MARGIN,
        background=theme['background'],
        border=theme['accent'],
        border_width=2,
        close_on_click=False,
        # No control here is focusable, so nothing routes through our
        # own _close() cleanup (change-listener/hook teardown) except
        # the mod+grave toggle itself. Without this, PopupGridLayout's
        # default keymap still closes on Escape directly (killing the
        # X window without telling make_show_minimap() about it), so
        # state['popup'] and the registered change listener would go
        # stale -- the very next Scrolling state change would silently
        # rebuild and re-show a popup the user just closed.
        keymap={'close': []},
        controls=controls,
    )


def make_show_minimap():
    """Build the mod+grave callback. Toggle behaviour like
    calendar_popup.make_show_calendar(): closing an open popup on a
    second press. While open, the popup registers itself as the active
    Scrolling instance's change listener and rebuilds on every change,
    and auto-closes if you cycle to a different layout."""
    state: dict = {'popup': None, 'layout': None}

    def _redraw() -> None:
        layout = state['layout']
        qtile = state['qtile']
        old_popup = state['popup']

        popup = _build_popup(qtile, layout)
        state['popup'] = popup
        popup.show(x=X_OFFSET, y=Y_OFFSET, relative_to=3, relative_to_bar=False)

        if old_popup is not None:
            old_popup.kill()

    def _on_layout_change(new_layout, group) -> None:
        if state['layout'] is not None and new_layout is not state['layout']:
            _close()

    def _close() -> None:
        layout = state['layout']
        popup = state['popup']
        if layout is not None:
            layout.clear_change_listener()
        if popup is not None and not popup._killed:
            popup.kill()
        hook.unsubscribe.layout_change(_on_layout_change)
        state['popup'] = None
        state['layout'] = None
        state['qtile'] = None

    @lazy.function
    def show_minimap(qtile):
        if state['popup'] is not None:
            _close()
            return

        layout = qtile.current_screen.group.layout
        if not isinstance(layout, Scrolling):
            return

        state['layout'] = layout
        state['qtile'] = qtile
        layout.set_change_listener(_redraw)
        hook.subscribe.layout_change(_on_layout_change)
        _redraw()

    return show_minimap
