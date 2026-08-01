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
from qtile_extras.popup.toolkit import PopupAbsoluteLayout, PopupText

from variables import theme

POPUP_WIDTH = 230
MARGIN = 15
X_OFFSET = -9
Y_OFFSET = 47

# Each Scrolling row gets a BAND_HEIGHT-pixel-tall vertical band: the
# column-width track occupies the top TRACK_HEIGHT pixels, the viewport
# indicator (only drawn on the active row, when it has columns)
# occupies the remaining VIEWPORT_HEIGHT pixels below it -- giving the
# indicator 1/3 the height of the track.
ROWS_PER_BAND = 3
BAND_HEIGHT = 18  # pixels per Scrolling row (track + indicator together)
TRACK_HEIGHT = BAND_HEIGHT * 2 // ROWS_PER_BAND
VIEWPORT_HEIGHT = BAND_HEIGHT - TRACK_HEIGHT

EMPTY_ROW_COLOR = theme['disabled'] + '55'  # low-opacity via 8-digit hex alpha


def _fractions_to_spans(fractions: list[float], total_width: int) -> list[tuple[int, int]]:
    """Convert width fractions (which must already sum to ~1) to
    (pixel_offset, pixel_width) pairs that sum exactly to total_width.
    Rounds the running cumulative sum at each boundary (rather than
    rounding each fraction independently) so per-segment rounding error
    can't leave gaps or overlaps between adjacent segments."""
    spans = []
    cumulative = 0.0
    prev_px = 0
    for frac in fractions:
        cumulative += frac
        next_px = round(cumulative * total_width)
        spans.append((prev_px, next_px - prev_px))
        prev_px = next_px
    return spans


def _build_popup(qtile, layout: Scrolling) -> PopupAbsoluteLayout:
    """Build a popup showing every row of `layout`. Rebuilt from scratch
    on every change rather than redrawn in place -- qtile_extras popups
    can't reflow after they're shown, the same constraint the calendar
    popup's month-paging hit (see calendar_popup._build_popup)."""
    geometry = build_minimap_geometry(layout)
    total_rows = max(1, len(geometry))
    popup_height = 2 * MARGIN + total_rows * BAND_HEIGHT
    content_width = POPUP_WIDTH - 2 * MARGIN

    controls = []
    for i, row_geo in enumerate(geometry):
        band_top = MARGIN + i * BAND_HEIGHT

        if not row_geo.segments:
            controls.append(PopupText(
                text='',
                name=f'row{i}_empty',
                pos_x=MARGIN, pos_y=band_top,
                width=content_width, height=TRACK_HEIGHT,
                background=EMPTY_ROW_COLOR,
            ))
            continue

        # width_fraction is a fraction of screen width, not of the row's
        # total -- a row of columns can sum to more (or less) than 1.0,
        # so normalize each column's fraction by the row's total before
        # converting to pixels, or segments overflow the popup's width.
        fractions = [frac for frac, _ in row_geo.segments]
        row_total = sum(fractions)
        normalized = [f / row_total for f in fractions] if row_total > 0 else fractions
        spans = _fractions_to_spans(normalized, content_width)
        for j, ((_frac, is_focused), (x_offset, span_width)) in enumerate(zip(row_geo.segments, spans)):
            color = theme['foreground'] if is_focused else theme['disabled']
            controls.append(PopupText(
                text='',
                name=f'row{i}_col{j}',
                pos_x=MARGIN + x_offset, pos_y=band_top,
                width=max(1, span_width), height=TRACK_HEIGHT,
                background=color,
            ))

        if row_geo.viewport is not None:
            start, end = row_geo.viewport
            v_offset = round(start * content_width)
            v_width = max(1, round((end - start) * content_width))
            controls.append(PopupText(
                text='',
                name=f'row{i}_viewport',
                pos_x=MARGIN + v_offset, pos_y=band_top + TRACK_HEIGHT,
                width=v_width, height=VIEWPORT_HEIGHT,
                background=theme['urgent'],
            ))

    return PopupAbsoluteLayout(
        qtile,
        width=POPUP_WIDTH,
        height=popup_height,
        margin=MARGIN,
        background=theme['background'],
        border=theme['accent'],
        border_width=2,
        close_on_click=False,
        # Nothing in this popup is focusable or keyboard-navigable, so
        # don't let it grab X input focus or subscribe the
        # client_focus/focus_change hooks that show()'s default
        # keyboard_navigation=True path uses -- those hooks call
        # self.kill() on any focus change other than the popup's own
        # window, which would otherwise fight every Scrolling navigation
        # command (each one calls self.group.focus(...), which fires
        # focus_change, before _notify_change() gets a chance to rebuild
        # the popup).
        keyboard_navigation=False,
        # No control here is focusable, so nothing routes through our
        # own _close() cleanup (change-listener/hook teardown) except
        # the mod+grave toggle itself. Without this, the popup's
        # default keymap still closes on Escape directly (killing the
        # X window without telling make_show_minimap() about it), so
        # state['popup'] and the registered change listener would go
        # stale -- the very next Scrolling state change would silently
        # rebuild and re-show a popup the user just closed. Kept as
        # belt-and-braces alongside keyboard_navigation=False above.
        keymap={'close': []},
        controls=controls,
    )


def make_show_minimap():
    """Build the mod+grave callback. Toggle behaviour like
    calendar_popup.make_show_calendar(): closing an open popup on a
    second press. While open, the popup registers itself as the active
    Scrolling instance's change listener and rebuilds on every change,
    and auto-closes if you cycle to a different layout."""
    state: dict = {'popup': None, 'layout': None, 'qtile': None}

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
        popup = state['popup']
        if popup is not None and not popup._killed:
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
