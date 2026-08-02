from __future__ import annotations

from dataclasses import dataclass

from qconfig.scrolling import Scrolling


@dataclass
class RowGeometry:
    """One Scrolling row's render data for the minimap.

    segments: (width_fraction, is_row_focus) per column, in order.
        is_row_focus marks that row's own remembered active_column --
        independent of is_active_row -- so the popup can distinguish
        "this row's last-focused column" (accent colour) from "the
        layout's truly active column" (foreground colour): the two
        coincide only when is_active_row is also true.
    is_active_row: whether this is the layout's currently active row.
    viewport: (start_fraction, end_fraction), in units of one real
        screen width, of the row that's currently visible on the real
        screen -- end - start is always exactly 1.0, since the real
        screen always shows exactly one screen's worth of the row
        regardless of how much content that row has (including none,
        for the trailing empty row while it's the active row). Only
        ever set on the active row, and only once the layout has been
        configured against a real screen at least once.
    """
    segments: list[tuple[float, bool]]
    is_active_row: bool
    viewport: tuple[float, float] | None


def build_minimap_geometry(layout: Scrolling) -> list[RowGeometry]:
    """Pure function: derive per-row column-width fractions, each row's
    own remembered focused column, and (for the active row only) the
    visible viewport span, from a Scrolling layout's current state.
    Touches no qtile_extras/X APIs, so it's fully unit-testable."""
    result: list[RowGeometry] = []
    for i, row in enumerate(layout.rows):
        is_active = i == layout.active_row_index
        segments = [
            (col.width_fraction, col is row.active_column)
            for col in row.columns
        ]

        viewport = None
        if is_active and layout._screen_rect is not None:
            screen_width = layout._screen_rect.width
            if screen_width > 0:
                start = row.x_offset / screen_width
                viewport = (start, start + 1.0)

        result.append(RowGeometry(segments=segments, is_active_row=is_active, viewport=viewport))
    return result


from libqtile import hook
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupAbsoluteLayout, PopupText

from qconfig.variables import theme

# SCREEN_HEIGHT is the one fixed anchor everything else scales from:
# a row's track is always exactly SCREEN_HEIGHT pixels tall, representing
# one real screen height. Width (and therefore the popup's overall size)
# is derived FROM that fixed height via the real screen's aspect ratio,
# rather than the other way around -- so an ultrawide monitor produces a
# wider popup with the same row height, not squashed rows in a
# fixed-width box.
SCREEN_HEIGHT = 60
MARGIN = 15
GAP = 4
X_OFFSET = -9
Y_OFFSET = 47

# Fallback width/height aspect ratio when the layout has never been
# configured against a real screen yet (so there's no real aspect ratio
# available to derive width from).
DEFAULT_ASPECT_RATIO = 16 / 9

VIEWPORT_COLOR = theme['urgent'] + 'af'  # ~85% opacity via 8-digit hex alpha

# Vertical inset for column rectangles, so they're drawn slightly
# shorter than the full track height -- the viewport background block
# (drawn at full track_height, behind the columns) then peeks out
# above/below the windows instead of being fully hidden behind them.
WINDOW_INSET = 4


def _content_width(layout: Scrolling, screen_height: int) -> int:
    """The popup's content width, derived from the fixed `screen_height`
    and the real screen's aspect ratio -- e.g. an ultrawide monitor
    produces a proportionally wider popup at the same row height,
    instead of squashing row height to fit a fixed popup width."""
    screen_rect = layout._screen_rect
    if screen_rect is not None and screen_rect.height > 0:
        aspect_ratio = screen_rect.width / screen_rect.height
    else:
        aspect_ratio = DEFAULT_ASPECT_RATIO
    return max(1, round(screen_height * aspect_ratio))


def _fractions_to_spans(fractions: list[float], total_width: int) -> list[tuple[int, int]]:
    """Convert width fractions (relative to `total_width` == one full
    screen width) into (pixel_offset, pixel_width) pairs. Fractions
    aren't required to sum to 1 -- if they sum to less, the returned
    spans end short of total_width; if more, they extend past it (the
    caller draws unclipped, so anything past the popup's own bounds is
    naturally cut off, matching a row with more than one screen's worth
    of columns). Rounds the running cumulative sum at each boundary
    (rather than rounding each fraction independently) so per-segment
    rounding error can't leave gaps or overlaps between adjacent
    segments, regardless of what the fractions sum to."""
    spans = []
    cumulative = 0.0
    prev_px = 0
    for frac in fractions:
        cumulative += frac
        next_px = round(cumulative * total_width)
        spans.append((prev_px, next_px - prev_px))
        prev_px = next_px
    return spans


def _viewport_control(name: str, viewport: tuple[float, float], band_top: int, screen_width: int, track_height: int) -> PopupText:
    """A low-opacity block spanning exactly one screen's width,
    positioned at `viewport`'s start (in units of screen_width)."""
    start, end = viewport
    v_start = round(start * screen_width)
    v_end = round(end * screen_width)
    return PopupText(
        text='',
        name=name,
        pos_x=MARGIN + v_start, pos_y=band_top,
        width=max(1, v_end - v_start), height=track_height,
        background=VIEWPORT_COLOR,
    )


def _build_popup(qtile, layout: Scrolling) -> PopupAbsoluteLayout:
    """Build a popup showing every row of `layout`. Rebuilt from scratch
    on every change rather than redrawn in place -- qtile_extras popups
    can't reflow after they're shown, the same constraint the calendar
    popup's month-paging hit (see calendar_popup._build_popup)."""
    all_geometry = build_minimap_geometry(layout)
    # The trailing empty row is only worth showing while the screen is
    # actually scrolled onto it (i.e. it's the active row) -- otherwise
    # it's just an empty placeholder nobody's looking at.
    geometry = [row_geo for row_geo in all_geometry if row_geo.segments or row_geo.is_active_row]
    total_rows = max(1, len(geometry))
    track_height = SCREEN_HEIGHT
    # screen_width is the fixed "one real screen" reference that column
    # fractions scale against -- unlike content_width below, it never
    # changes with row content, so a 50%-wide window is always half of
    # screen_width regardless of what else is in its row.
    screen_width = _content_width(layout, track_height)
    # The popup itself must be wide enough to show every row in full --
    # a row summing to more than one screen (e.g. 3 half-width windows)
    # needs a wider popup, not clipped content. content_width is sized
    # to the widest row (falling back to one screen for rows that don't
    # exceed it).
    widest_row_fraction = max(
        [1.0] + [sum(frac for frac, _ in row_geo.segments) for row_geo in geometry]
    )
    content_width = round(widest_row_fraction * screen_width)
    popup_width = content_width + 2 * MARGIN
    popup_height = 2 * MARGIN + total_rows * track_height + (total_rows - 1) * GAP

    controls = []
    for i, row_geo in enumerate(geometry):
        band_top = MARGIN + i * (track_height + GAP)

        if not row_geo.segments:
            # Only reachable when this is the active row (see the
            # filter above) -- no columns to draw, so just the yellow
            # "screen" block itself, with no background behind it.
            if row_geo.viewport is not None:
                controls.append(_viewport_control(
                    f'row{i}_viewport', row_geo.viewport, band_top, screen_width, track_height,
                ))
            continue

        # width_fraction is already a fraction of screen_width, so this
        # scales each column against a fixed "one screen" reference --
        # deliberately NOT normalized to the row's own total. A row
        # whose columns sum to less than one screen (e.g. a single
        # window at 50%) draws shorter than a full screen's width, not
        # stretched to fill it; a row summing to more than one screen
        # draws its full extent too, since content_width/popup_width
        # above were sized to fit it.
        fractions = [frac for frac, _ in row_geo.segments]
        spans = _fractions_to_spans(fractions, screen_width)

        if row_geo.viewport is not None:
            # Added before the column controls so it sits behind them.
            controls.append(_viewport_control(
                f'row{i}_viewport', row_geo.viewport, band_top, screen_width, track_height,
            ))

        for j, ((_frac, is_row_focus), (x_offset, span_width)) in enumerate(zip(row_geo.segments, spans)):
            if is_row_focus and row_geo.is_active_row:
                color = theme['foreground']  # the layout's truly active window
            elif is_row_focus:
                color = theme['accent']  # this row's own remembered focus
            else:
                color = theme['disabled']
            controls.append(PopupText(
                text='',
                name=f'row{i}_col{j}',
                pos_x=MARGIN + x_offset + GAP // 2, pos_y=band_top + WINDOW_INSET,
                width=max(1, span_width - GAP), height=max(1, track_height - 2 * WINDOW_INSET),
                background=color,
            ))

    return PopupAbsoluteLayout(
        qtile,
        width=popup_width,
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
