from __future__ import annotations

from dataclasses import dataclass

from libqtile import hook
from libqtile.configurable import Configurable
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupAbsoluteLayout, PopupText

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


# Last-resort width/height aspect ratio, used only when the layout has
# never been configured against a real screen AND no live qtile instance
# is available to ask either (e.g. the qtile=None path unit tests use).
DEFAULT_ASPECT_RATIO = 16 / 9


def _content_width(layout: Scrolling, screen_height: int, qtile=None) -> int:
    """The popup's content width, derived from the fixed `screen_height`
    and the real screen's aspect ratio -- e.g. an ultrawide monitor
    produces a proportionally wider popup at the same row height,
    instead of squashing row height to fit a fixed popup width. Prefers
    the layout's own last-configured screen; if that's not available yet,
    falls back to the live qtile instance's current screen; only falls
    back to DEFAULT_ASPECT_RATIO if neither is available."""
    screen_rect = layout._screen_rect
    if screen_rect is not None and screen_rect.height > 0:
        aspect_ratio = screen_rect.width / screen_rect.height
    elif qtile is not None and qtile.current_screen.height > 0:
        aspect_ratio = qtile.current_screen.width / qtile.current_screen.height
    else:
        aspect_ratio = DEFAULT_ASPECT_RATIO
    return max(1, round(screen_height * aspect_ratio))


class ScrollingMinimapPopup(Configurable):
    """Build and show the mod+grave Scrolling-layout minimap popup."""

    defaults = [
        ("screen_height", 60, "Fixed pixel height each row's track represents -- one real screen height"),
        ("margin", 15, "Margin around the popup's edge"),
        ("gap", 4, "Gap between rows, and between columns within a row"),
        ("x_offset", -9, "Horizontal popup offset relative to the bar"),
        ("y_offset", 47, "Vertical popup offset relative to the bar"),
        ("window_inset", 4, "Vertical inset for column rectangles, so the viewport block peeks out above/below them"),
        ("focused_color", "#ffffff", "Colour of the layout's truly active column"),
        ("row_focus_color", "#ffffff", "Colour of another row's own remembered focus"),
        ("unfocused_color", "#000000", "Colour of every other column"),
        ("viewport_color", "#ffffff", "Colour of the viewport indicator block (bake in your own alpha/opacity if desired)"),
        ("background", "#000000", "Popup background colour"),
        ("border", "#ffffff", "Popup border colour"),
    ]

    def __init__(self, **config):
        Configurable.__init__(self, **config)
        self.add_defaults(ScrollingMinimapPopup.defaults)
        self._popup = None
        self._layout = None
        self._qtile = None

    def _viewport_control(self, name, viewport, band_top, screen_width, track_height):
        """A low-opacity block spanning exactly one screen's width,
        positioned at `viewport`'s start (in units of screen_width)."""
        start, end = viewport
        v_start = round(start * screen_width)
        v_end = round(end * screen_width)
        return PopupText(
            text='',
            name=name,
            pos_x=self.margin + v_start, pos_y=band_top,
            width=max(1, v_end - v_start), height=track_height,
            background=self.viewport_color,
        )

    def _build_popup(self, qtile, layout: Scrolling) -> PopupAbsoluteLayout:
        """Build a popup showing every row of `layout`. Rebuilt from
        scratch on every change rather than redrawn in place --
        qtile_extras popups can't reflow after they're shown, the same
        constraint the calendar popup's month-paging hit."""
        all_geometry = build_minimap_geometry(layout)
        # The trailing empty row is only worth showing while the screen is
        # actually scrolled onto it (i.e. it's the active row) -- otherwise
        # it's just an empty placeholder nobody's looking at.
        geometry = [row_geo for row_geo in all_geometry if row_geo.segments or row_geo.is_active_row]
        total_rows = max(1, len(geometry))
        track_height = self.screen_height
        # screen_width is the fixed "one real screen" reference that column
        # fractions scale against -- unlike content_width below, it never
        # changes with row content, so a 50%-wide window is always half of
        # screen_width regardless of what else is in its row.
        screen_width = _content_width(layout, track_height, qtile)
        # The popup itself must be wide enough to show every row in full --
        # a row summing to more than one screen (e.g. 3 half-width windows)
        # needs a wider popup, not clipped content. content_width is sized
        # to the widest row (falling back to one screen for rows that don't
        # exceed it).
        widest_row_fraction = max(
            [1.0] + [sum(frac for frac, _ in row_geo.segments) for row_geo in geometry]
        )
        content_width = round(widest_row_fraction * screen_width)
        popup_width = content_width + 2 * self.margin
        popup_height = 2 * self.margin + total_rows * track_height + (total_rows - 1) * self.gap

        controls = []
        for i, row_geo in enumerate(geometry):
            band_top = self.margin + i * (track_height + self.gap)

            if not row_geo.segments:
                # Only reachable when this is the active row (see the
                # filter above) -- no columns to draw, so just the yellow
                # "screen" block itself, with no background behind it.
                if row_geo.viewport is not None:
                    controls.append(self._viewport_control(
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
                controls.append(self._viewport_control(
                    f'row{i}_viewport', row_geo.viewport, band_top, screen_width, track_height,
                ))

            for j, ((_frac, is_row_focus), (x_offset, span_width)) in enumerate(zip(row_geo.segments, spans)):
                if is_row_focus and row_geo.is_active_row:
                    color = self.focused_color  # the layout's truly active window
                elif is_row_focus:
                    color = self.row_focus_color  # this row's own remembered focus
                else:
                    color = self.unfocused_color
                controls.append(PopupText(
                    text='',
                    name=f'row{i}_col{j}',
                    pos_x=self.margin + x_offset + self.gap // 2, pos_y=band_top + self.window_inset,
                    width=max(1, span_width - self.gap), height=max(1, track_height - 2 * self.window_inset),
                    background=color,
                ))

        return PopupAbsoluteLayout(
            qtile,
            width=popup_width,
            height=popup_height,
            margin=self.margin,
            background=self.background,
            border=self.border,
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
            # X window without telling show() about it), so self._popup
            # and the registered change listener would go stale -- the
            # very next Scrolling state change would silently rebuild and
            # re-show a popup the user just closed. Kept as belt-and-braces
            # alongside keyboard_navigation=False above.
            keymap={'close': []},
            controls=controls,
        )

    def show(self):
        """Build the mod+grave callback. Toggle behaviour: closing an
        open popup on a second press. While open, the popup registers
        itself as the active Scrolling instance's change listener and
        rebuilds on every change, and auto-closes if you cycle to a
        different layout."""

        def _redraw() -> None:
            layout = self._layout
            qtile = self._qtile
            old_popup = self._popup

            popup = self._build_popup(qtile, layout)
            self._popup = popup
            popup.show(x=self.x_offset, y=self.y_offset, relative_to=3, relative_to_bar=False)

            if old_popup is not None:
                old_popup.kill()

        def _on_layout_change(new_layout, group) -> None:
            if self._layout is not None and new_layout is not self._layout:
                _close()

        def _close() -> None:
            layout = self._layout
            popup = self._popup
            if layout is not None:
                layout.clear_change_listener()
            if popup is not None and not popup._killed:
                popup.kill()
            hook.unsubscribe.layout_change(_on_layout_change)
            self._popup = None
            self._layout = None
            self._qtile = None

        @lazy.function
        def _show(qtile):
            popup = self._popup
            if popup is not None and not popup._killed:
                _close()
                return

            layout = qtile.current_screen.group.layout
            if not isinstance(layout, Scrolling):
                return

            self._layout = layout
            self._qtile = qtile
            layout.set_change_listener(_redraw)
            hook.subscribe.layout_change(_on_layout_change)
            _redraw()

        return _show()
