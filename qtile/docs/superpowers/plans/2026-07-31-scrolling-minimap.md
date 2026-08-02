# Scrolling Layout Minimap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a live-updating minimap popup (`mod+grave`) that shows every row and column of the Scrolling layout, with the focused column and current on-screen viewport highlighted.

**Architecture:** `Scrolling` gains a single optional change-listener slot, invoked explicitly at the end of every state-mutating command. A new `minimap_popup.py` module (mirroring `calendar_popup.py`'s factory-toggle pattern) registers itself as that listener while open, and on every change rebuilds and re-shows a fresh `qtile_extras` popup (popups can't reflow in place after `.show()`), tearing down the previous one only after the new one is visible. Column-width proportions are rendered using a fine-grained `PopupGridLayout` grid (100 columns) so segment widths approximate real `width_fraction` values.

**Tech Stack:** Python 3.14, `qtile_extras.popup.toolkit` (`PopupGridLayout`, `PopupText`), pytest via the project's `.venv`.

## Global Constraints

- Colors come from the live `theme` dict (`from variables import theme`) — never hardcode hex values.
- Tests must not require a live X connection — construct popups with `qtile=None`, following the existing `test_calendar_popup.py`/`test_layout_help.py` pattern.
- The minimap is read-only: no click-to-jump, no drag-to-resize (per spec Scope).
- The popup is a no-op while any layout other than `Scrolling` is active (checked via `isinstance(layout, Scrolling)`), and auto-closes if you cycle away from Scrolling while it's open.
- Every state-mutating `Scrolling` command must notify a registered change listener exactly once per real state change — never on a no-op (e.g. `left()` at the first column), and never from `Scrolling.layout()` (the per-frame relayout entry point qtile's core calls on every redraw, not a user-initiated change).
- `Scrolling.set_change_listener`/`clear_change_listener` are plain methods, not `@expose_command()` — they're called directly by `minimap_popup.py` via a Python object reference, never through the `lazy.layout.X()` command graph.
- Reuses the existing `.venv`/pytest setup already present in `qtile/` — no new dependencies.

---

### Task 1: Change-listener plumbing in `Scrolling`

**Files:**
- Modify: `qtile/scrolling.py` (all line numbers below refer to the file's current state, 447 lines)
- Test: `qtile/test_scrolling.py`

**Interfaces:**
- Produces: `Scrolling.set_change_listener(callback: Callable[[], None]) -> None`, `Scrolling.clear_change_listener() -> None`. After `set_change_listener(cb)`, every real state change on that instance calls `cb()` with no arguments, exactly once per change, until `clear_change_listener()` is called.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_scrolling.py`:

```python
def test_set_change_listener_invoked_on_state_change():
    layout = make_layout()
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    a = FakeWindow("a")
    layout.add_client(a)

    assert calls == [1]


def test_clear_change_listener_stops_notifications():
    layout = make_layout()
    calls = []
    layout.set_change_listener(lambda: calls.append(1))
    layout.clear_change_listener()

    a = FakeWindow("a")
    layout.add_client(a)

    assert calls == []


def test_no_op_left_does_not_notify():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.left()  # already at index 0: no-op

    assert calls == []


def test_notify_fires_for_group_focus_commands():
    """Covers the commands that call self.group.focus(...) instead of
    self.group.layout_all() -- next/previous/left/right/focus_first/
    focus_last -- which the naive "wrap layout_all()" approach would
    have missed entirely."""
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.next()
    assert calls == [1]

    layout.previous()
    assert calls == [1, 1]

    layout.right()
    assert calls == [1, 1, 1]

    layout.left()
    assert calls == [1, 1, 1, 1]

    layout.focus_last()
    assert calls == [1, 1, 1, 1, 1]

    layout.focus_first()
    assert calls == [1, 1, 1, 1, 1, 1]


def test_notify_fires_for_layout_all_commands():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.grow_width()
    assert calls == [1]
    layout.shrink_width()
    assert calls == [1, 1]
    layout.reset_width()
    assert calls == [1, 1, 1]
    layout.maximize()
    assert calls == [1, 1, 1, 1]
    layout.normalize()
    assert calls == [1, 1, 1, 1, 1]


def test_notify_fires_for_row_switching_and_shuffle_commands():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.down()
    assert calls == [1]
    layout.up()
    assert calls == [1, 1]
    layout.shuffle_down()
    assert calls == [1, 1, 1]
    layout.shuffle_up()
    assert calls == [1, 1, 1, 1]


def test_notify_fires_for_shuffle_left_right_and_move_commands():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.shuffle_left()
    assert calls == [1]
    layout.shuffle_right()
    assert calls == [1, 1]
    layout.move_down()
    assert calls == [1, 1, 1]
    layout.move_up()
    assert calls == [1, 1, 1, 1]


def test_notify_fires_for_remove():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.remove(a)

    assert calls == [1]


def test_layout_call_does_not_notify():
    """Scrolling.layout() is qtile's per-frame relayout entry point,
    called on every redraw -- not a user-initiated change. It must
    never fire the change listener, or every screen redraw (idle or
    not) would rebuild the minimap popup."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    render(layout, [a])

    assert calls == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -v -k "change_listener or notify_fires or no_op_left or layout_call_does_not_notify"`
Expected: FAIL with `AttributeError: 'Scrolling' object has no attribute 'set_change_listener'`.

- [ ] **Step 3: Add the listener slot and helper**

In `qtile/scrolling.py`, add `from typing import Callable` to the imports:

```python
from __future__ import annotations

from typing import Callable

from libqtile.backend.base import Window
from libqtile.command.base import expose_command
from libqtile.config import ScreenRect
from libqtile.layout.base import Layout
```

In `Scrolling.__init__` (currently lines 62-67), add the listener slot:

```python
    def __init__(self, **config) -> None:
        Layout.__init__(self, **config)
        self.add_defaults(Scrolling.defaults)
        self.rows: list[Row] = [Row()]
        self.active_row_index: int = 0
        self._screen_rect: ScreenRect | None = None
        self._change_listener: Callable[[], None] | None = None
```

In `Scrolling.clone` (currently lines 69-74), reset it on the per-group clone (a minimap popup opened for one group's Scrolling instance must not silently notify a different group's popup):

```python
    def clone(self, group):
        c = Layout.clone(self, group)
        c.rows = [Row()]
        c.active_row_index = 0
        c._screen_rect = None
        c._change_listener = None
        return c
```

Add these three methods directly after `_focused_window` (currently ends at line 106, right before the `# -- Layout API` comment on line 108):

```python
    def set_change_listener(self, callback: Callable[[], None]) -> None:
        self._change_listener = callback

    def clear_change_listener(self) -> None:
        self._change_listener = None

    def _notify_change(self) -> None:
        if self._change_listener is not None:
            self._change_listener()
```

- [ ] **Step 4: Add `_notify_change()` calls to every state-mutating command**

Each replacement below shows the complete method as it should read after the change (matching the file's current content shown in this task's Files section).

In `add_client` (currently lines 110-117):

```python
    def add_client(self, client: Window) -> None:
        row = self.rows[self.active_row_index]
        col = Column(client, self.default_width_fraction)
        insert_at = row.active_index + 1 if row.columns else 0
        row.columns.insert(insert_at, col)
        row.active_index = insert_at
        self._ensure_trailing_empty_row()
        self._scroll_into_view(row)
        self._notify_change()
```

In `remove` (currently lines 119-139), add the call right before the final `return`:

```python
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
```

Do **not** add a call to `layout()` (currently lines 141-153) — it's qtile's per-frame relayout entry point, not a user command; see `test_layout_call_does_not_notify`.

In `focus_first` (currently lines 191-197):

```python
    @expose_command()
    def focus_first(self) -> None:
        """Focus the first window in the first non-empty row."""
        for row in self.rows:
            if row.columns:
                self.group.focus(row.columns[0].window, True)
                self._notify_change()
                return
```

In `focus_last` (currently lines 199-205):

```python
    @expose_command()
    def focus_last(self) -> None:
        """Focus the last window in the last non-empty row."""
        for row in reversed(self.rows):
            if row.columns:
                self.group.focus(row.columns[-1].window, True)
                self._notify_change()
                return
```

In `next` (currently lines 225-232):

```python
    @expose_command()
    def next(self) -> None:
        row = self.rows[self.active_row_index]
        current = row.active_column
        if current is None:
            return
        nxt = self.focus_next(current.window) or row.columns[0].window
        self.group.focus(nxt, True)
        self._notify_change()
```

In `previous` (currently lines 234-241):

```python
    @expose_command()
    def previous(self) -> None:
        row = self.rows[self.active_row_index]
        current = row.active_column
        if current is None:
            return
        prev = self.focus_previous(current.window) or row.columns[-1].window
        self.group.focus(prev, True)
        self._notify_change()
```

In `left` (currently lines 254-260):

```python
    @expose_command()
    def left(self) -> None:
        row = self.rows[self.active_row_index]
        if row.active_index > 0:
            row.active_index -= 1
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)
            self._notify_change()
```

In `right` (currently lines 262-268):

```python
    @expose_command()
    def right(self) -> None:
        row = self.rows[self.active_row_index]
        if row.active_index < len(row.columns) - 1:
            row.active_index += 1
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)
            self._notify_change()
```

In `_land_on_active_row` (currently lines 286-302) — this single method backs `up`, `down`, `shuffle_up`, and `shuffle_down`, all of which only call it after already confirming a real change happened (their own guards return early otherwise), so one call at the very end covers all four commands:

```python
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
```

In `grow_width` (currently lines 329-340):

```python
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
```

In `shrink_width` (currently lines 342-353):

```python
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
```

In `reset_width` (currently lines 355-364):

```python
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
```

In `maximize` (currently lines 366-381):

```python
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
```

In `normalize` (currently lines 383-391):

```python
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
```

In `shuffle_left` (currently lines 395-403):

```python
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
```

In `shuffle_right` (currently lines 405-413):

```python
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
```

In `_move_to_row` (currently lines 425-447) — this backs both `move_up` and `move_down`, one call at the end covers both:

```python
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
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -v`
Expected: All tests PASS (existing tests plus the ones added in Step 1).

- [ ] **Step 6: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add change-listener plumbing to Scrolling for the minimap popup"
```

---

### Task 2: Pure minimap geometry function

**Files:**
- Create: `qtile/minimap_popup.py` (this task adds only the geometry piece; Task 3 adds the popup construction to the same file)
- Test: Create `qtile/test_minimap_popup.py`

**Interfaces:**
- Consumes: `Scrolling` (from `qtile/scrolling.py`) — reads `layout.rows`, `layout.active_row_index`, `layout._screen_rect`, `Row.columns`, `Row.active_column`, `Row.x_offset`, `Column.width_fraction`, `Column.pixel_width(screen_width)`.
- Produces: `RowGeometry` dataclass and `build_minimap_geometry(layout: Scrolling) -> list[RowGeometry]`, consumed by Task 3's `_build_popup`.

- [ ] **Step 1: Write the failing tests**

Create `qtile/test_minimap_popup.py`:

```python
from libqtile.config import ScreenRect

import minimap_popup
import scrolling

SCREEN = ScreenRect(0, 0, 1200, 800)


class FakeWindow:
    def __init__(self, name):
        self.name = name
        self.has_focus = False
        self.hidden = None
        self.x = self.y = self.width = self.height = self.borderwidth = None
        self.bordercolor = None

    def place(self, x, y, width, height, borderwidth, bordercolor, margin=None):
        self.x, self.y, self.width, self.height = x, y, width, height
        self.borderwidth, self.bordercolor = borderwidth, bordercolor

    def hide(self):
        self.hidden = True

    def unhide(self):
        self.hidden = False


class FakeGroup:
    def __init__(self):
        self.current_window = None
        self.layout = None

    def focus(self, win, warp=True):
        if self.layout:
            self.layout.focus(win)
        self.current_window = win

    def layout_all(self):
        pass


def make_layout():
    layout = scrolling.Scrolling()
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    return layout


def render(layout, windows, screen_rect=SCREEN):
    layout.layout(windows, screen_rect)


def test_geometry_reports_one_entry_per_row_including_trailing_empty():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert len(geometry) == 2
    assert geometry[1].segments == []
    assert geometry[1].is_active_row is False


def test_geometry_reports_segment_fractions_and_focused_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].segments == [(0.5, False), (0.5, True)]
    assert geometry[0].is_active_row is True


def test_geometry_marks_the_correct_row_active():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].is_active_row is False
    assert geometry[1].is_active_row is True


def test_geometry_has_no_viewport_before_the_layout_is_ever_configured():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    # No render() call: layout._screen_rect is still None.

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].viewport is None


def test_geometry_has_no_viewport_on_inactive_rows():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].viewport is None
    assert geometry[1].viewport is not None


def test_geometry_viewport_reflects_scroll_position():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(3)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)

    geometry = minimap_popup.build_minimap_geometry(layout)

    # 3 columns * 0.5 * 1200px = 600px each, total row width 1800px.
    # After scrolling to the 3rd column, x_offset == 600 (see
    # test_scrolling.py's test_configure_hides_columns_fully_off_screen
    # for the identical scroll math worked out in detail).
    assert geometry[0].viewport == (600 / 1800, 1.0)


def test_geometry_no_viewport_on_the_trailing_empty_row_even_if_active():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    render(layout, [a])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[1].is_active_row is True
    assert geometry[1].viewport is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_minimap_popup.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'minimap_popup'`.

- [ ] **Step 3: Write the geometry function**

Create `qtile/minimap_popup.py`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_minimap_popup.py -v`
Expected: All 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add qtile/minimap_popup.py qtile/test_minimap_popup.py
git commit -m "Add pure geometry function for the Scrolling minimap popup"
```

---

### Task 3: Popup construction, rebuild-on-change wiring, and keybinding

**Files:**
- Modify: `qtile/minimap_popup.py` (adds to the file from Task 2)
- Modify: `qtile/test_minimap_popup.py`
- Modify: `qtile/config.py`

**Interfaces:**
- Consumes: `build_minimap_geometry(layout) -> list[RowGeometry]` and `RowGeometry` from Task 2; `Scrolling.set_change_listener`/`clear_change_listener` from Task 1.
- Produces: `make_show_minimap() -> LazyCall`, wired to `mod+grave` in `config.py`, following the exact same construction/return pattern as `calendar_popup.make_show_calendar()` and `layout_help.make_show_layout_help()`.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_minimap_popup.py`:

```python
def test_fractions_to_spans_sums_exactly_to_total_cols():
    spans = minimap_popup._fractions_to_spans([1 / 3, 1 / 3, 1 / 3], 100)
    assert sum(span for _, span in spans) == 100


def test_fractions_to_spans_has_no_gaps_or_overlaps():
    spans = minimap_popup._fractions_to_spans([0.5, 0.3, 0.2], 100)
    offset = 0
    for col_offset, col_span in spans:
        assert col_offset == offset
        offset += col_span
    assert offset == 100


def test_fractions_to_spans_single_full_width_column():
    spans = minimap_popup._fractions_to_spans([1.0], 100)
    assert spans == [(0, 100)]


def test_build_popup_makes_one_row_group_per_scrolling_row():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = minimap_popup._build_popup(None, layout)

    # 2 Scrolling rows (the row with "a" plus the trailing empty row).
    assert popup.rows == 2 * minimap_popup.ROWS_PER_BAND


def test_build_popup_control_count_matches_columns_plus_viewport():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])
    layout.right()
    render(layout, [a, b])

    popup = minimap_popup._build_popup(None, layout)

    # Row 0: 2 column segments + 1 viewport indicator (it's active and
    # has columns). Row 1 (trailing empty): 1 placeholder control.
    assert len(popup.controls) == 2 + 1 + 1


def test_build_popup_disables_escape_close():
    """Escape closing the popup directly (bypassing make_show_minimap's
    own _close()) would leak the registered change listener and
    layout_change hook subscription -- see the comment on the
    PopupGridLayout(...) call in _build_popup."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = minimap_popup._build_popup(None, layout)

    assert popup.keys['close'] == []


def test_build_popup_empty_row_gets_a_single_placeholder_control():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = minimap_popup._build_popup(None, layout)

    names = {c.name for c in popup.controls}
    assert "row1_empty" in names
    assert not any(n.startswith("row1_col") for n in names)


def test_make_show_minimap_is_a_noop_on_a_non_scrolling_layout():
    """Can't easily fake a full qtile.current_screen.group.layout chain
    here without a live qtile instance -- this is exercised end-to-end
    only via manual Xephyr verification. This test just confirms the
    factory returns a callable LazyCall without raising."""
    show_minimap = minimap_popup.make_show_minimap()
    assert show_minimap is not None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_minimap_popup.py -v -k "fractions_to_spans or build_popup or make_show_minimap"`
Expected: FAIL with `AttributeError: module 'minimap_popup' has no attribute '_fractions_to_spans'`.

- [ ] **Step 3: Add popup construction and wiring to `minimap_popup.py`**

Append to `qtile/minimap_popup.py` (below `build_minimap_geometry`):

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_minimap_popup.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Wire the keybinding in `config.py`**

Add the import alongside the other same-style imports (find the line `from layout_help import make_show_layout_help` in `qtile/config.py` and add directly below it, keeping alphabetical order among these local-module imports):

```python
from minimap_popup import make_show_minimap
```

Find where `keys.append(Key([mod], 'slash', make_show_layout_help(keys)()))` appears in `qtile/config.py` (after the main `keys` list is defined) and add directly below it:

```python
keys.append(Key([mod], 'grave', make_show_minimap()()))
```

- [ ] **Step 6: Run the full regression suite**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py test_layout_help.py test_calendar_popup.py test_minimap_popup.py -v`
Expected: All tests PASS.

- [ ] **Step 7: Commit**

```bash
git add qtile/minimap_popup.py qtile/test_minimap_popup.py qtile/config.py
git commit -m "Add Scrolling minimap popup with live rebuild-on-change and mod+grave binding"
```
