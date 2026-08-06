from __future__ import annotations

from typing import Callable

from libqtile.backend.base import Window
from libqtile.command.base import expose_command
from libqtile.config import ScreenRect
from libqtile.layout.base import Layout

WIDTH_PRESETS = [1 / 3, 1 / 2, 2 / 3, 1.0]
DEFAULT_WIDTH_FRACTION = 0.5


class Column:
    """A single window and the fraction of screen width it occupies."""

    def __init__(self, window: Window, width_fraction: float = DEFAULT_WIDTH_FRACTION) -> None:
        self.window = window
        self.width_fraction = width_fraction
        # Set while maximized, to the width_fraction to restore on un-maximize.
        self.pre_maximize_fraction: float | None = None


class Row:
    """An ordered list of Columns, scrolled horizontally as a unit."""

    def __init__(self) -> None:
        self.columns: list[Column] = []
        self.active_index: int = 0
        self.x_offset: int = 0

    def __len__(self) -> int:
        return len(self.columns)

    @property
    def active_column(self) -> Column | None:
        if not self.columns:
            return None
        return self.columns[self.active_index]

    def index_of(self, window: Window) -> int | None:
        for i, col in enumerate(self.columns):
            if col.window is window:
                return i
        return None

    def column_spans(self, screen_width: int) -> list[tuple[int, int]]:
        """(pixel_offset, pixel_width) for each column, rounding the
        running cumulative sum at each boundary rather than each column's
        width_fraction independently -- independent rounding can make a
        row's total pixel width overshoot screen_width by a px or more
        even when the fractions sum to exactly 1.0 (e.g. two 0.5-fraction
        columns on a 1919px screen each round(959.5) up to 960), which
        would otherwise make a row appear too wide to fit and scroll
        depending on which column is focused."""
        spans = []
        cumulative = 0.0
        prev_px = 0
        for col in self.columns:
            cumulative += col.width_fraction
            next_px = round(cumulative * screen_width)
            spans.append((prev_px, next_px - prev_px))
            prev_px = next_px
        return spans


class Scrolling(Layout):
    """Niri-style scrollable-tiling layout: horizontally scrolling rows,
    switched vertically, with adjustable column widths."""

    defaults = [
        ("border_focus", "#0000ff", "Border colour(s) for the window when focused"),
        ("border_normal", "#000000", "Border colour(s) for the window when not focused"),
        ("border_width", 2, "Border width"),
        ("margin", 0, "Margin of the layout (int or list of ints [N E S W])"),
        ("default_width_fraction", DEFAULT_WIDTH_FRACTION, "Width fraction given to new columns"),
        ("width_presets", WIDTH_PRESETS, "Ordered width fractions cycled by grow_width/shrink_width"),
        ("center_focused_column", False, "Center the focused column in the screen instead of edge-aligning it"),
    ]

    def __init__(self, **config) -> None:
        Layout.__init__(self, **config)
        self.add_defaults(Scrolling.defaults)
        self.rows: list[Row] = [Row()]
        self.active_row_index: int = 0
        self._screen_rect: ScreenRect | None = None
        self._change_listener: Callable[[], None] | None = None

    def clone(self, group):
        c = Layout.clone(self, group)
        c.rows = [Row()]
        c.active_row_index = 0
        c._screen_rect = None
        c._change_listener = None
        return c

    def _find_row(self, window: Window):
        for i, row in enumerate(self.rows):
            if row.index_of(window) is not None:
                return i, row
        return None, None

    def _ensure_trailing_empty_row(self) -> None:
        if self.rows[-1].columns:
            self.rows.append(Row())

    # Two adjacent columns can each independently round to a width that's
    # individually correct but whose sum is a pixel or so wider than the
    # screen (cumulative per-boundary rounding error), making it impossible
    # for both to ever be simultaneously fully visible. Tolerating that much
    # of the focused column being clipped avoids re-scrolling -- and so
    # shifting whatever's already on screen -- to chase an unreachable
    # "fully visible" state.
    _EDGE_TOLERANCE_PX = 1

    def _scroll_into_view(self, row: Row) -> None:
        if self._screen_rect is None or not row.columns:
            row.x_offset = 0
            return
        screen_width = self._screen_rect.width
        spans = row.column_spans(screen_width)
        left, width = spans[row.active_index]
        right = left + width
        if self.center_focused_column:
            row.x_offset = left + width // 2 - screen_width // 2
        elif left < row.x_offset - self._EDGE_TOLERANCE_PX:
            row.x_offset = left
        elif right > row.x_offset + screen_width + self._EDGE_TOLERANCE_PX:
            row.x_offset = right - screen_width
        total_width = spans[-1][0] + spans[-1][1] if spans else 0
        if total_width > screen_width:
            row.x_offset = max(0, min(row.x_offset, total_width - screen_width))
        else:
            row.x_offset = 0

    def _focused_window(self) -> Window | None:
        col = self.rows[self.active_row_index].active_column
        return col.window if col else None

    def set_change_listener(self, callback: Callable[[], None]) -> None:
        self._change_listener = callback

    def clear_change_listener(self) -> None:
        self._change_listener = None

    def _notify_change(self) -> None:
        if self._change_listener is not None:
            self._change_listener()

    # -- Layout API -------------------------------------------------------

    def add_client(self, client: Window) -> None:
        row = self.rows[self.active_row_index]
        col = Column(client, self.default_width_fraction)
        insert_at = row.active_index + 1 if row.columns else 0
        row.columns.insert(insert_at, col)
        row.active_index = insert_at
        self._ensure_trailing_empty_row()
        self._scroll_into_view(row)
        self._notify_change()

    def remove(self, client: Window) -> Window | None:
        row_index, row = self._find_row(client)
        if row is None:
            return None
        idx = row.index_of(client)
        del row.columns[idx]
        if row.columns:
            if idx < row.active_index:
                row.active_index -= 1
            elif idx == row.active_index:
                row.active_index = min(idx, len(row.columns) - 1)
            # idx > row.active_index: active_index unchanged
        elif row_index != len(self.rows) - 1:
            del self.rows[row_index]
            if self.active_row_index > row_index:
                self.active_row_index -= 1
            elif self.active_row_index >= len(self.rows):
                self.active_row_index = len(self.rows) - 1
        self._ensure_trailing_empty_row()
        self._scroll_into_view(self.rows[self.active_row_index])
        self._notify_change()
        return self._focused_window()

    def layout(self, windows, screen_rect: ScreenRect) -> None:
        # row.x_offset is a pixel value computed against the previous
        # screen_rect's width. If the group has moved to a screen of a
        # different width (or the screen was resized) since the last
        # layout pass, that stale offset no longer corresponds to any
        # valid scroll position -- re-anchor every row on the active
        # column before configuring windows, or they can render
        # off-screen while still marked visible.
        if self._screen_rect is None or self._screen_rect.width != screen_rect.width:
            self._screen_rect = screen_rect
            for row in self.rows:
                self._scroll_into_view(row)
        Layout.layout(self, windows, screen_rect)

    def configure(self, client: Window, screen_rect: ScreenRect) -> None:
        self._screen_rect = screen_rect
        row_index, row = self._find_row(client)
        if row is None or row_index != self.active_row_index:
            client.hide()
            return
        col_index = row.index_of(client)
        col_offset, width = row.column_spans(screen_rect.width)[col_index]
        x = screen_rect.x - row.x_offset + col_offset
        if x + width <= screen_rect.x or x >= screen_rect.x + screen_rect.width:
            client.hide()
            return
        # A column straddling the screen edge (partially scrolled into
        # view) would otherwise be placed at its full width, which
        # bleeds the window past screen_rect's bounds onto whatever's
        # physically next to it (another monitor, or nothing). Clip x
        # and width to the screen's bounds so only the on-screen portion
        # is ever actually placed.
        left = max(x, screen_rect.x)
        right = min(x + width, screen_rect.x + screen_rect.width)
        x, width = left, right - left
        # A sliver narrower than the border itself would make the
        # place() call below compute a negative width -- treat it the
        # same as fully off-screen instead of rendering with a bogus
        # negative dimension.
        if width <= self.border_width * 2:
            client.hide()
            return
        border_color = self.border_focus if client.has_focus else self.border_normal
        client.place(
            x,
            screen_rect.y,
            width - self.border_width * 2,
            screen_rect.height - self.border_width * 2,
            self.border_width,
            border_color,
            margin=self.margin,
        )
        client.unhide()

    def focus(self, client: Window) -> None:
        row_index, row = self._find_row(client)
        if row is None:
            return
        self.active_row_index = row_index
        row.active_index = row.index_of(client)
        self._scroll_into_view(row)

    @expose_command()
    def focus_first(self) -> None:
        """Focus the first window in the first non-empty row."""
        for row in self.rows:
            if row.columns:
                self.group.focus(row.columns[0].window, True)
                self._notify_change()
                return

    @expose_command()
    def focus_last(self) -> None:
        """Focus the last window in the last non-empty row."""
        for row in reversed(self.rows):
            if row.columns:
                self.group.focus(row.columns[-1].window, True)
                self._notify_change()
                return

    def focus_next(self, win: Window) -> Window | None:
        _, row = self._find_row(win)
        if row is None:
            return None
        idx = row.index_of(win)
        if idx + 1 < len(row.columns):
            return row.columns[idx + 1].window
        return None

    def focus_previous(self, win: Window) -> Window | None:
        _, row = self._find_row(win)
        if row is None:
            return None
        idx = row.index_of(win)
        if idx > 0:
            return row.columns[idx - 1].window
        return None

    @expose_command()
    def next(self) -> None:
        row = self.rows[self.active_row_index]
        current = row.active_column
        if current is None:
            return
        nxt = self.focus_next(current.window) or row.columns[0].window
        self.group.focus(nxt, True)
        self._notify_change()

    @expose_command()
    def previous(self) -> None:
        row = self.rows[self.active_row_index]
        current = row.active_column
        if current is None:
            return
        prev = self.focus_previous(current.window) or row.columns[-1].window
        self.group.focus(prev, True)
        self._notify_change()

    @expose_command()
    def info(self) -> dict:
        d = Layout.info(self)
        d.update(
            rows=[[c.window.name for c in row.columns] for row in self.rows],
            active_row=self.active_row_index,
        )
        return d

    # -- Horizontal scroll --------------------------------------------------

    @expose_command()
    def left(self) -> None:
        row = self.rows[self.active_row_index]
        if row.active_index > 0:
            row.active_index -= 1
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)
            self._notify_change()

    @expose_command()
    def right(self) -> None:
        row = self.rows[self.active_row_index]
        if row.active_index < len(row.columns) - 1:
            row.active_index += 1
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)
            self._notify_change()

    # -- Row switching --------------------------------------------------

    @expose_command()
    def up(self) -> None:
        if self.active_row_index == 0:
            return
        self.active_row_index -= 1
        self._land_on_active_row()

    @expose_command()
    def down(self) -> None:
        if self.active_row_index >= len(self.rows) - 1:
            return
        self.active_row_index += 1
        self._land_on_active_row()

    @expose_command()
    def toggle_center_focus(self) -> None:
        """Flip center_focused_column and immediately re-apply it to every
        row's scroll position (not just the active row) -- otherwise rows
        you're not currently on keep a stale centered x_offset that never
        gets corrected until you happen to re-focus a column whose position
        doesn't already fall inside the stale window."""
        self.center_focused_column = not self.center_focused_column
        for row in self.rows:
            # When toggling to edge-align, reset x_offset to force the
            # edge-align logic to recalculate from scratch
            if not self.center_focused_column:
                row.x_offset = 0
            self._scroll_into_view(row)
        self.group.layout_all()
        self._notify_change()

    def _land_on_active_row(self) -> None:
        row = self.rows[self.active_row_index]
        if row.columns:
            row.active_index = min(row.active_index, len(row.columns) - 1)
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)
        else:
            # Landing on the trailing empty row leaves no window to focus.
            # `group.focus(None)` is a no-op in real qtile (it short-circuits
            # on a falsy `win`), so `group.current_window` keeps pointing at
            # whatever was focused before, even though configure() will hide
            # that window's row on this relayout. X input focus can therefore
            # end up directed at a hidden window until the user opens a new
            # window or scrolls back to a non-empty row. This is a known,
            # accepted UX rough edge -- fixing it would mean reaching into
            # qtile's focus model, which is out of scope here.
            self.group.layout_all()
        self._notify_change()

    @expose_command()
    def shuffle_up(self) -> None:
        """Swap the active row with the row above it."""
        idx = self.active_row_index
        if idx == 0 or idx >= len(self.rows) - 1:
            return
        self.rows[idx - 1], self.rows[idx] = self.rows[idx], self.rows[idx - 1]
        self.active_row_index -= 1
        self._land_on_active_row()

    @expose_command()
    def shuffle_down(self) -> None:
        """Swap the active row with the row below it."""
        idx = self.active_row_index
        # idx must stay short of the last content row: the final row is
        # always the trailing empty row (see _ensure_trailing_empty_row),
        # and swapping it into the middle would leave it there permanently.
        if idx >= len(self.rows) - 2:
            return
        self.rows[idx], self.rows[idx + 1] = self.rows[idx + 1], self.rows[idx]
        self.active_row_index += 1
        self._land_on_active_row()

    # -- Width cycling ----------------------------------------------------

    @expose_command()
    def grow_width(self) -> None:
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        idx = self.width_presets.index(col.width_fraction)
        if idx < len(self.width_presets) - 1:
            col.width_fraction = self.width_presets[idx + 1]
            col.pre_maximize_fraction = None
            self._scroll_into_view(row)
            self.group.layout_all()
            self._notify_change()

    @expose_command()
    def shrink_width(self) -> None:
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        idx = self.width_presets.index(col.width_fraction)
        if idx > 0:
            col.width_fraction = self.width_presets[idx - 1]
            col.pre_maximize_fraction = None
            self._scroll_into_view(row)
            self.group.layout_all()
            self._notify_change()

    @expose_command()
    def bulk_grow_width(self) -> None:
        """Step every column in the active row to the next width preset
        together, using the active column's current preset as the
        reference point for which step to take."""
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        idx = self.width_presets.index(col.width_fraction)
        if idx < len(self.width_presets) - 1:
            new_fraction = self.width_presets[idx + 1]
            for c in row.columns:
                c.width_fraction = new_fraction
                c.pre_maximize_fraction = None
            self._scroll_into_view(row)
            self.group.layout_all()
            self._notify_change()

    @expose_command()
    def bulk_shrink_width(self) -> None:
        """Step every column in the active row to the previous width
        preset together, using the active column's current preset as the
        reference point for which step to take."""
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        idx = self.width_presets.index(col.width_fraction)
        if idx > 0:
            new_fraction = self.width_presets[idx - 1]
            for c in row.columns:
                c.width_fraction = new_fraction
                c.pre_maximize_fraction = None
            self._scroll_into_view(row)
            self.group.layout_all()
            self._notify_change()

    @expose_command()
    def reset_width(self) -> None:
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        col.width_fraction = self.default_width_fraction
        col.pre_maximize_fraction = None
        self._scroll_into_view(row)
        self.group.layout_all()
        self._notify_change()

    @expose_command()
    def maximize(self) -> None:
        """Toggle the focused column between full width and whatever width
        it had before -- restores that previous width on the second call."""
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        if col.pre_maximize_fraction is None:
            col.pre_maximize_fraction = col.width_fraction
            col.width_fraction = 1.0
        else:
            col.width_fraction = col.pre_maximize_fraction
            col.pre_maximize_fraction = None
        self._scroll_into_view(row)
        self.group.layout_all()
        self._notify_change()

    @expose_command()
    def normalize(self) -> None:
        """Reset every column in every row to the default width."""
        for row in self.rows:
            for col in row.columns:
                col.width_fraction = self.default_width_fraction
                col.pre_maximize_fraction = None
            self._scroll_into_view(row)
        self.group.layout_all()
        self._notify_change()

    # -- Shuffle within row -------------------------------------------------

    @expose_command()
    def shuffle_left(self) -> None:
        row = self.rows[self.active_row_index]
        idx = row.active_index
        if idx > 0:
            row.columns[idx - 1], row.columns[idx] = row.columns[idx], row.columns[idx - 1]
            row.active_index -= 1
            self._scroll_into_view(row)
            self.group.layout_all()
            self._notify_change()

    @expose_command()
    def shuffle_right(self) -> None:
        row = self.rows[self.active_row_index]
        idx = row.active_index
        if idx < len(row.columns) - 1:
            row.columns[idx + 1], row.columns[idx] = row.columns[idx], row.columns[idx + 1]
            row.active_index += 1
            self._scroll_into_view(row)
            self.group.layout_all()
            self._notify_change()

    @expose_command()
    def move_to_start(self) -> None:
        """Move the active column to the front of its row."""
        row = self.rows[self.active_row_index]
        idx = row.active_index
        if idx <= 0 or idx >= len(row.columns):
            return
        col = row.columns.pop(idx)
        row.columns.insert(0, col)
        row.active_index = 0
        self._scroll_into_view(row)
        self.group.layout_all()
        self._notify_change()

    @expose_command()
    def move_to_end(self) -> None:
        """Move the active column to the back of its row."""
        row = self.rows[self.active_row_index]
        idx = row.active_index
        if idx < 0 or idx >= len(row.columns) - 1:
            return
        col = row.columns.pop(idx)
        row.columns.append(col)
        row.active_index = len(row.columns) - 1
        self._scroll_into_view(row)
        self.group.layout_all()
        self._notify_change()

    # -- Move across rows ---------------------------------------------------

    @expose_command()
    def move_up(self) -> None:
        self._move_to_row(self.active_row_index - 1)

    @expose_command()
    def move_down(self) -> None:
        self._move_to_row(self.active_row_index + 1)

    def _move_to_row(self, target_index: int) -> None:
        if target_index < 0 or target_index >= len(self.rows):
            return
        source_index = self.active_row_index
        source_row = self.rows[source_index]
        col = source_row.active_column
        if col is None:
            return
        del source_row.columns[source_row.active_index]
        target_row = self.rows[target_index]
        insert_at = target_row.active_index + 1 if target_row.columns else 0
        target_row.columns.insert(insert_at, col)
        target_row.active_index = insert_at
        if source_row.columns:
            source_row.active_index = min(source_row.active_index, len(source_row.columns) - 1)
        elif source_index != len(self.rows) - 1:
            del self.rows[source_index]
            if target_index > source_index:
                target_index -= 1
        self.active_row_index = target_index
        self._ensure_trailing_empty_row()
        self._scroll_into_view(self.rows[self.active_row_index])
        self.group.focus(col.window, True)
        self._notify_change()
