# ScrollingRows Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `ScrollingRows`, a custom qtile layout (Niri-style scrollable tiling: horizontally scrolling rows of windows, switched vertically, with adjustable column widths), and wire it into this qtile config.

**Architecture:** A single module `scrolling.py` at the repo root defines `Column` (one window + width fraction), `Row` (ordered list of Columns with its own horizontal scroll offset), and `ScrollingRows(Layout)` (list of Rows + active-row index). Only the active row is ever rendered; switching rows is an instant visibility swap, not simultaneous 2D scrolling. `config.py` imports the class, adds an instance to the `layouts` tuple, and adds new `Key()` bindings.

**Tech Stack:** Python 3.14, qtile 0.36 (installed system-wide via pacman at `/usr/lib/python3.14/site-packages/libqtile`), pytest (via a local `uv`-managed venv, since pytest isn't installed system-wide and qtile's own X11-backed test harness needs an Xvfb/Xephyr display server this environment doesn't have running).

## Global Constraints

- Follow the existing dotfiles pattern: a standalone module imported into `config.py` (see `sticky.py`, `custom_widgets.py`), not a fork of qtile itself.
- No wraparound: `left()`/`right()` stop at row edges, `up()`/`down()` stop at the first/last row, `grow_width()`/`shrink_width()` clamp at the preset list ends.
- Width presets are exactly `[1/3, 1/2, 2/3, 1.0]`; new columns and `reset_width()` use `0.5` (not itself in the preset list's growth path from either end, but an exact preset value so `list.index()` lookups always succeed).
- One window per column — no in-column stacking (explicitly out of scope per the approved spec).
- The rows list always contains exactly one trailing empty `Row` after the last non-empty row; any other row that becomes empty is deleted immediately.
- `next()`/`previous()`/`focus_next()`/`focus_previous()` cycle within the active row only — they do not cross rows.
- Run tests with `.venv/bin/pytest test_scrolling.py -v` from `/home/derek/dev/dotfiles/qtile`.

---

### Task 1: Core data model — Column, Row, ScrollingRows skeleton (add/remove/configure/focus cycling)

**Files:**
- Create: `qtile/scrolling.py`
- Create: `qtile/test_scrolling.py`
- Modify: `dotfiles/.gitignore` (add `qtile/.venv/`)

**Interfaces:**
- Produces: `scrolling.Column(window, width_fraction=0.5)` with `.window`, `.width_fraction`, `.pixel_width(screen_width) -> int`.
- Produces: `scrolling.Row()` with `.columns: list[Column]`, `.active_index: int`, `.x_offset: int`, `.active_column -> Column | None`, `.index_of(window) -> int | None`.
- Produces: `scrolling.ScrollingRows()` — a qtile `Layout` subclass with `.rows: list[Row]`, `.active_row_index: int`, plus standard `Layout` API: `add_client`, `remove`, `configure`, `focus`, `focus_first`, `focus_last`, `focus_next`, `focus_previous`, `next`, `previous`, `info`.
- Produces (test helpers in `test_scrolling.py`, reused by every later task): `FakeWindow(name)`, `FakeGroup()`, `SCREEN` (a 1200x800 `ScreenRect`), `make_layout() -> ScrollingRows` (with `._group` set to a `FakeGroup`), `render(layout, windows, screen_rect=SCREEN)` (calls `layout.layout(...)`), `all_windows(layout) -> list[FakeWindow]`.

- [ ] **Step 1: Set up the test venv**

```bash
cd /home/derek/dev/dotfiles/qtile
uv venv --system-site-packages .venv --python 3.14
uv pip install --python .venv/bin/python pytest
```

- [ ] **Step 2: Gitignore the venv**

Add a line to `/home/derek/dev/dotfiles/.gitignore`:

```
*.pyc
qtile/.venv/
```

- [ ] **Step 3: Write the failing tests**

Create `qtile/test_scrolling.py`:

```python
from libqtile.config import ScreenRect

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

    def __repr__(self):
        return f"FakeWindow({self.name!r})"


class FakeGroup:
    def __init__(self):
        self.current_window = None
        self.layout_all_calls = 0

    def focus(self, win, warp=True):
        self.current_window = win
        self.layout_all_calls += 1

    def layout_all(self):
        self.layout_all_calls += 1


def make_layout():
    layout = scrolling.ScrollingRows()
    layout._group = FakeGroup()
    return layout


def render(layout, windows, screen_rect=SCREEN):
    layout.layout(windows, screen_rect)


def all_windows(layout):
    return [c.window for row in layout.rows for c in row.columns]


def test_add_client_places_window_at_default_width():
    layout = make_layout()
    win = FakeWindow("one")
    layout.add_client(win)
    render(layout, [win])
    assert win.hidden is False
    assert win.x == 0
    assert win.width == round(0.5 * 1200) - layout.border_width * 2


def test_new_window_inserts_after_focused_column():
    layout = make_layout()
    one, two, three = FakeWindow("one"), FakeWindow("two"), FakeWindow("three")
    layout.add_client(one)
    layout.add_client(two)
    layout.focus(one)
    layout.add_client(three)
    row = layout.rows[0]
    assert [c.window.name for c in row.columns] == ["one", "three", "two"]
    assert row.active_column.window is three


def test_rows_always_have_one_trailing_empty_row():
    layout = make_layout()
    win = FakeWindow("one")
    layout.add_client(win)
    assert len(layout.rows) == 2
    assert layout.rows[-1].columns == []


def test_remove_last_window_in_non_trailing_row_prunes_it():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.remove(a)
    assert len(layout.rows) == 2
    assert [c.window.name for c in layout.rows[0].columns] == ["b"]
    assert layout.rows[1].columns == []
    assert layout.active_row_index == 0


def test_focus_next_and_previous_do_not_wrap():
    layout = make_layout()
    one, two = FakeWindow("one"), FakeWindow("two")
    layout.add_client(one)
    layout.add_client(two)
    assert layout.focus_next(two) is None
    assert layout.focus_previous(one) is None
    assert layout.focus_next(one) is two
    assert layout.focus_previous(two) is one


def test_next_and_previous_focus_group():
    layout = make_layout()
    one, two = FakeWindow("one"), FakeWindow("two")
    layout.add_client(one)
    layout.add_client(two)
    layout.focus(one)
    layout.next()
    assert layout._group.current_window is two
    layout.previous()
    assert layout._group.current_window is one


def test_configure_hides_windows_not_in_active_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, all_windows(layout))
    assert a.hidden is True
    assert b.hidden is False
```

- [ ] **Step 4: Run tests to verify they fail**

```bash
.venv/bin/pytest test_scrolling.py -v
```

Expected: collection error (`ModuleNotFoundError: No module named 'scrolling'` or `ImportError`), since `scrolling.py` doesn't exist yet.

- [ ] **Step 5: Implement the skeleton**

Create `qtile/scrolling.py`:

```python
from __future__ import annotations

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

    def pixel_width(self, screen_width: int) -> int:
        return round(self.width_fraction * screen_width)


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


class ScrollingRows(Layout):
    """Niri-style scrollable-tiling layout: horizontally scrolling rows,
    switched vertically, with adjustable column widths."""

    defaults = [
        ("border_focus", "#0000ff", "Border colour(s) for the window when focused"),
        ("border_normal", "#000000", "Border colour(s) for the window when not focused"),
        ("border_width", 2, "Border width"),
        ("margin", 0, "Margin of the layout (int or list of ints [N E S W])"),
        ("default_width_fraction", DEFAULT_WIDTH_FRACTION, "Width fraction given to new columns"),
        ("width_presets", WIDTH_PRESETS, "Ordered width fractions cycled by grow_width/shrink_width"),
    ]

    def __init__(self, **config) -> None:
        Layout.__init__(self, **config)
        self.add_defaults(ScrollingRows.defaults)
        self.rows: list[Row] = [Row()]
        self.active_row_index: int = 0
        self._screen_rect: ScreenRect | None = None

    def clone(self, group):
        c = Layout.clone(self, group)
        c.rows = [Row()]
        c.active_row_index = 0
        c._screen_rect = None
        return c

    def _find_row(self, window: Window):
        for i, row in enumerate(self.rows):
            if row.index_of(window) is not None:
                return i, row
        return None, None

    def _ensure_trailing_empty_row(self) -> None:
        if self.rows[-1].columns:
            self.rows.append(Row())

    def _scroll_into_view(self, row: Row) -> None:
        if self._screen_rect is None or not row.columns:
            row.x_offset = 0
            return
        screen_width = self._screen_rect.width
        left = sum(c.pixel_width(screen_width) for c in row.columns[: row.active_index])
        width = row.columns[row.active_index].pixel_width(screen_width)
        right = left + width
        if left < row.x_offset:
            row.x_offset = left
        elif right > row.x_offset + screen_width:
            row.x_offset = right - screen_width

    def _focused_window(self) -> Window | None:
        col = self.rows[self.active_row_index].active_column
        return col.window if col else None

    # -- Layout API -------------------------------------------------------

    def add_client(self, client: Window) -> None:
        row = self.rows[self.active_row_index]
        col = Column(client, self.default_width_fraction)
        insert_at = row.active_index + 1 if row.columns else 0
        row.columns.insert(insert_at, col)
        row.active_index = insert_at
        self._ensure_trailing_empty_row()
        self._scroll_into_view(row)

    def remove(self, client: Window) -> Window | None:
        row_index, row = self._find_row(client)
        if row is None:
            return None
        idx = row.index_of(client)
        del row.columns[idx]
        if row.columns:
            row.active_index = min(idx, len(row.columns) - 1)
        elif row_index != len(self.rows) - 1:
            del self.rows[row_index]
            if self.active_row_index > row_index:
                self.active_row_index -= 1
            elif self.active_row_index >= len(self.rows):
                self.active_row_index = len(self.rows) - 1
        self._ensure_trailing_empty_row()
        self._scroll_into_view(self.rows[self.active_row_index])
        return self._focused_window()

    def configure(self, client: Window, screen_rect: ScreenRect) -> None:
        self._screen_rect = screen_rect
        row_index, row = self._find_row(client)
        if row is None or row_index != self.active_row_index:
            client.hide()
            return
        col_index = row.index_of(client)
        x = (
            screen_rect.x
            - row.x_offset
            + sum(c.pixel_width(screen_rect.width) for c in row.columns[:col_index])
        )
        width = row.columns[col_index].pixel_width(screen_rect.width)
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

    def focus_first(self) -> Window | None:
        for row in self.rows:
            if row.columns:
                return row.columns[0].window
        return None

    def focus_last(self) -> Window | None:
        for row in reversed(self.rows):
            if row.columns:
                return row.columns[-1].window
        return None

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

    def next(self) -> None:
        row = self.rows[self.active_row_index]
        current = row.active_column
        if current is None:
            return
        nxt = self.focus_next(current.window) or row.columns[0].window
        self.group.focus(nxt, True)

    def previous(self) -> None:
        row = self.rows[self.active_row_index]
        current = row.active_column
        if current is None:
            return
        prev = self.focus_previous(current.window) or row.columns[-1].window
        self.group.focus(prev, True)

    @expose_command()
    def info(self) -> dict:
        d = Layout.info(self)
        d.update(
            rows=[[c.window.name for c in row.columns] for row in self.rows],
            active_row=self.active_row_index,
        )
        return d
```

- [ ] **Step 6: Run tests to verify they pass**

```bash
.venv/bin/pytest test_scrolling.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py .gitignore
git commit -m "Add ScrollingRows layout skeleton with add/remove/configure/focus"
```

---

### Task 2: Horizontal scroll (`left`/`right` follow focus)

**Files:**
- Modify: `qtile/scrolling.py` (add `left()`/`right()` after `info()`)
- Modify: `qtile/test_scrolling.py` (append tests)

**Interfaces:**
- Consumes: `ScrollingRows._scroll_into_view(row)`, `Row.active_index`, `Row.active_column` from Task 1.
- Produces: `ScrollingRows.left()`, `ScrollingRows.right()` — exposed commands, no-ops at row edges.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_scrolling.py`:

```python
def test_left_and_right_stop_at_row_edges():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.left()
    layout.left()
    assert layout.rows[0].active_index == 0
    layout.right()
    layout.right()
    layout.right()
    assert layout.rows[0].active_index == 1


def test_right_scrolls_viewport_to_keep_focused_column_visible():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        # Render after each add, like real qtile does (add_client is
        # followed by a relayout) -- screen_rect must be known before
        # add_client's implicit scroll bookkeeping is meaningful.
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)
    assert layout.rows[0].active_index == 2
    focused = windows[2]
    assert focused.hidden is False
    assert focused.x >= 0
    assert focused.x + focused.width + layout.border_width * 2 <= SCREEN.width


def test_left_scrolls_viewport_back():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    for _ in range(3):
        layout.right()
    layout.left()
    render(layout, windows)
    assert layout.rows[0].active_index == 2
    focused = windows[2]
    assert focused.x >= 0
    assert focused.x + focused.width + layout.border_width * 2 <= SCREEN.width
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/bin/pytest test_scrolling.py -v -k "left_and_right or scrolls_viewport"
```

Expected: FAIL with `AttributeError: 'ScrollingRows' object has no attribute 'left'`.

- [ ] **Step 3: Implement `left()`/`right()`**

Add to `qtile/scrolling.py`, after `info()`:

```python
    # -- Horizontal scroll --------------------------------------------------

    @expose_command()
    def left(self) -> None:
        row = self.rows[self.active_row_index]
        if row.active_index > 0:
            row.active_index -= 1
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)

    @expose_command()
    def right(self) -> None:
        row = self.rows[self.active_row_index]
        if row.active_index < len(row.columns) - 1:
            row.active_index += 1
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_scrolling.py -v
```

Expected: all tests PASS (10 total).

- [ ] **Step 5: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add horizontal column-focus scrolling to ScrollingRows"
```

---

### Task 3: Row switching (`up`/`down`)

**Files:**
- Modify: `qtile/scrolling.py` (add `up()`/`down()`/`_land_on_active_row()` after `right()`)
- Modify: `qtile/test_scrolling.py` (append tests)

**Interfaces:**
- Consumes: `ScrollingRows.active_row_index`, `Row.columns`, `FakeGroup.layout_all_calls` from earlier tasks.
- Produces: `ScrollingRows.up()`, `ScrollingRows.down()` — instant row-visibility swap, no wraparound.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_scrolling.py`:

```python
def test_down_switches_to_next_row_and_focuses_its_window():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.down()
    assert layout.active_row_index == 1
    assert layout._group.current_window is b


def test_down_onto_trailing_empty_row_relayouts_without_focusing():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls_before = layout._group.layout_all_calls
    layout.down()
    assert layout.active_row_index == 1
    assert layout._group.layout_all_calls > calls_before


def test_up_and_down_do_not_wrap_past_edges():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.up()
    assert layout.active_row_index == 0
    layout.down()
    layout.down()
    assert layout.active_row_index == 1


def test_configure_after_down_hides_previous_row_and_shows_new_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.down()
    render(layout, all_windows(layout))
    assert a.hidden is True
    assert b.hidden is False
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/bin/pytest test_scrolling.py -v -k "down_ or up_and_down or after_down"
```

Expected: FAIL with `AttributeError: 'ScrollingRows' object has no attribute 'down'`.

- [ ] **Step 3: Implement `up()`/`down()`**

Add to `qtile/scrolling.py`, after `right()`:

```python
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

    def _land_on_active_row(self) -> None:
        row = self.rows[self.active_row_index]
        if row.columns:
            row.active_index = min(row.active_index, len(row.columns) - 1)
            self._scroll_into_view(row)
            self.group.focus(row.active_column.window, True)
        else:
            self.group.layout_all()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_scrolling.py -v
```

Expected: all tests PASS (14 total).

- [ ] **Step 5: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add vertical row switching to ScrollingRows"
```

---

### Task 4: Width cycling (`grow_width`/`shrink_width`/`reset_width`)

**Files:**
- Modify: `qtile/scrolling.py` (add after `_land_on_active_row()`)
- Modify: `qtile/test_scrolling.py` (append tests)

**Interfaces:**
- Consumes: `ScrollingRows.width_presets`, `ScrollingRows.default_width_fraction`, `Column.width_fraction` from Task 1.
- Produces: `ScrollingRows.grow_width()`, `ScrollingRows.shrink_width()`, `ScrollingRows.reset_width()`.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_scrolling.py`:

```python
def test_grow_width_cycles_through_presets_and_clamps():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    assert layout.rows[0].active_column.width_fraction == 0.5
    layout.grow_width()
    assert layout.rows[0].active_column.width_fraction == 2 / 3
    layout.grow_width()
    assert layout.rows[0].active_column.width_fraction == 1.0
    layout.grow_width()
    assert layout.rows[0].active_column.width_fraction == 1.0


def test_shrink_width_cycles_through_presets_and_clamps():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.shrink_width()
    assert layout.rows[0].active_column.width_fraction == 1 / 3
    layout.shrink_width()
    assert layout.rows[0].active_column.width_fraction == 1 / 3


def test_reset_width_restores_default():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.grow_width()
    layout.grow_width()
    layout.reset_width()
    assert layout.rows[0].active_column.width_fraction == 0.5
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/bin/pytest test_scrolling.py -v -k "width"
```

Expected: FAIL with `AttributeError: 'ScrollingRows' object has no attribute 'grow_width'`.

- [ ] **Step 3: Implement width cycling**

Add to `qtile/scrolling.py`, after `_land_on_active_row()`:

```python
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
            self._scroll_into_view(row)
            self.group.layout_all()

    @expose_command()
    def shrink_width(self) -> None:
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        idx = self.width_presets.index(col.width_fraction)
        if idx > 0:
            col.width_fraction = self.width_presets[idx - 1]
            self._scroll_into_view(row)
            self.group.layout_all()

    @expose_command()
    def reset_width(self) -> None:
        row = self.rows[self.active_row_index]
        col = row.active_column
        if col is None:
            return
        col.width_fraction = self.default_width_fraction
        self._scroll_into_view(row)
        self.group.layout_all()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_scrolling.py -v
```

Expected: all tests PASS (17 total).

- [ ] **Step 5: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add column width preset cycling to ScrollingRows"
```

---

### Task 5: Shuffle within row (`shuffle_left`/`shuffle_right`)

**Files:**
- Modify: `qtile/scrolling.py` (add after `reset_width()`)
- Modify: `qtile/test_scrolling.py` (append tests)

**Interfaces:**
- Consumes: `Row.columns`, `Row.active_index` from Task 1.
- Produces: `ScrollingRows.shuffle_left()`, `ScrollingRows.shuffle_right()` — reorder within row, no-op at edges.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_scrolling.py`:

```python
def test_shuffle_right_swaps_with_next_column():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(a)
    layout.shuffle_right()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["b", "a", "c"]
    assert row.active_column.window is a


def test_shuffle_left_swaps_with_previous_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.shuffle_left()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["b", "a"]
    assert row.active_column.window is b


def test_shuffle_stops_at_row_edges():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    layout.shuffle_left()
    assert [col.window.name for col in layout.rows[0].columns] == ["a", "b"]
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/bin/pytest test_scrolling.py -v -k "shuffle"
```

Expected: FAIL with `AttributeError: 'ScrollingRows' object has no attribute 'shuffle_right'`.

- [ ] **Step 3: Implement shuffle**

Add to `qtile/scrolling.py`, after `reset_width()`:

```python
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

    @expose_command()
    def shuffle_right(self) -> None:
        row = self.rows[self.active_row_index]
        idx = row.active_index
        if idx < len(row.columns) - 1:
            row.columns[idx + 1], row.columns[idx] = row.columns[idx], row.columns[idx + 1]
            row.active_index += 1
            self._scroll_into_view(row)
            self.group.layout_all()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_scrolling.py -v
```

Expected: all tests PASS (20 total).

- [ ] **Step 5: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add in-row column shuffling to ScrollingRows"
```

---

### Task 6: Move window across rows (`move_up`/`move_down`)

**Files:**
- Modify: `qtile/scrolling.py` (add after `shuffle_right()`)
- Modify: `qtile/test_scrolling.py` (append tests)

**Interfaces:**
- Consumes: `ScrollingRows._ensure_trailing_empty_row()`, `ScrollingRows._scroll_into_view()`, `Row.active_column` from Task 1.
- Produces: `ScrollingRows.move_up()`, `ScrollingRows.move_down()`, `ScrollingRows._move_to_row(target_index)` — relocates the focused column, pruning/creating rows per the trailing-empty-row invariant.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_scrolling.py`:

```python
def test_move_down_repacks_when_source_row_empties():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.move_down()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["a"]
    assert layout.rows[-1].columns == []
    assert len(layout.rows) == 2
    assert layout._group.current_window is a


def test_move_down_to_existing_row_inserts_after_its_focused_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.move_down()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["b", "a"]
    assert layout.rows[-1].columns == []
    assert len(layout.rows) == 2
    assert layout._group.current_window is a


def test_move_up_relocates_window_to_row_above():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.move_up()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["a", "b"]
    assert layout.rows[-1].columns == []
    assert len(layout.rows) == 2
    assert layout._group.current_window is b


def test_move_up_at_top_row_is_noop():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.move_up()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["a"]


def test_move_down_from_trailing_empty_row_is_noop():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.move_down()
    assert layout.active_row_index == 1
    assert layout.rows[0].columns[0].window.name == "a"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
.venv/bin/pytest test_scrolling.py -v -k "move_up or move_down"
```

Expected: FAIL with `AttributeError: 'ScrollingRows' object has no attribute 'move_down'`.

- [ ] **Step 3: Implement move-across-rows**

Add to `qtile/scrolling.py`, after `shuffle_right()`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_scrolling.py -v
```

Expected: all tests PASS (25 total).

- [ ] **Step 5: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add move-window-across-rows commands to ScrollingRows"
```

---

### Task 7: Wire into config.py and manually verify

**Files:**
- Modify: `qtile/config.py:6` (import), `qtile/config.py:187-190,195-196,203-204` (extend existing chained key commands), `qtile/config.py:289-299` (add to `layouts` tuple), plus new `Key()` entries near line 172 (Tab cycling) for the row/column-focus movement.

**Interfaces:**
- Consumes: `scrolling.ScrollingRows`, and all commands from Tasks 1-6 (`left`, `right`, `up`, `down`, `shuffle_left`, `shuffle_right`, `grow_width`, `shrink_width`, `reset_width`, `move_up`, `move_down`).

No test file changes in this task — `config.py` is qtile's runtime config, not something `pytest` imports (it references live `qtile`/`hook`/screen state), so this task is verified manually via `qtile cmd-obj` / a nested Xephyr session rather than automated tests.

**Note on keybindings:** the design spec's draft bindings collide with existing ones in this config — `mod+Left/Right` is already `screen.prev_group()/next_group()` (config.py:164-165) and `mod+shift+Left/Right` is already `prev_screen()/next_screen()` (config.py:179-180), both global (not layout-gated), so they can't be reused. `mod+bracketleft/bracketright` is already bound to `lazy.layout.shuffle_left()/shuffle_right()` (config.py:203-204) — that's the exact command name this layout also uses, so it's reused as-is with no edit needed. `mod+equal/minus` (config.py:187-188) and `mod+control+Up/Down` (config.py:195-196) already chain multiple layout-specific commands per key (only the active layout's matching command fires, per the existing pattern with `increase_ratio`/`grow_main` and `add`/`swap_column_right`) — `grow_width`/`shrink_width` are added to that same chain. Fresh `h`/`j`/`k`/`l`/`0` keys (none currently bound; group-switch hotkeys are digits `1`-`9`) cover the rest.

- [ ] **Step 1: Add the import**

In `qtile/config.py`, after the line `from sticky import toggle_sticky_windows` (line 17):

```python
from scrolling import ScrollingRows
```

- [ ] **Step 2: Add the layout instance**

In `qtile/config.py`, inside the `layouts = (...)` tuple (starts at line 289), add as the first entry so it's the default on startup:

```python
layouts = (
    ScrollingRows(**layout_defaults),
    layout.Tile(ratio=0.5, shift_windows=True, **layout_defaults),
    layout.Max(**layout_defaults),
    layout.RatioTile(**layout_defaults),
    layout.Matrix(**layout_defaults),
    layout.VerticalTile(**layout_defaults),
    layout.MonadTall(**layout_defaults),
```

(leave the remaining existing entries — `MonadThreeCol`, `Columns` — unchanged below this point).

- [ ] **Step 3: Extend the existing chained-command keys**

In `qtile/config.py`, change line 187-188 from:

```python
    Key([mod], 'equal', lazy.layout.increase_ratio(), lazy.layout.grow_main()),
    Key([mod], 'minus', lazy.layout.decrease_ratio(), lazy.layout.shrink_main()),
```

to:

```python
    Key([mod], 'equal', lazy.layout.increase_ratio(), lazy.layout.grow_main(), lazy.layout.grow_width()),
    Key([mod], 'minus', lazy.layout.decrease_ratio(), lazy.layout.shrink_main(), lazy.layout.shrink_width()),
```

- [ ] **Step 4: Add new keys for column focus, row switching, and move-across-rows**

In `qtile/config.py`, after the `Key([mod, 'shift'], 'Tab', lazy.layout.previous())` line (line 173), add:

```python
    # ScrollingRows: move focus between columns/rows
    Key([mod], 'h', lazy.layout.left()),
    Key([mod], 'l', lazy.layout.right()),
    Key([mod], 'j', lazy.layout.down()),
    Key([mod], 'k', lazy.layout.up()),

    # ScrollingRows: move focused window to the row above/below
    Key([mod, 'shift'], 'j', lazy.layout.move_down()),
    Key([mod, 'shift'], 'k', lazy.layout.move_up()),

    # ScrollingRows: reset focused column to its default width
    Key([mod], '0', lazy.layout.reset_width()),
```

- [ ] **Step 5: Verify config loads without errors**

```bash
cd /home/derek/dev/dotfiles/qtile
.venv/bin/python -c "
import sys
sys.path.insert(0, '.')
import config
print('layouts:', [l.name for l in config.layouts])
print('OK')
"
```

Expected: prints a `layouts:` list including `scrollingrows` first, then `OK`, no traceback.

- [ ] **Step 6: Manual verification in Xephyr**

```bash
cd /home/derek/dev/dotfiles/qtile
Xephyr -screen 1280x800 :1 &
DISPLAY=:1 .venv/bin/python -m libqtile start -c config.py &
```

With focus on the Xephyr window, open several terminals (whatever `cmd_launcher`/`cmd_file_manager` resolve to in `variables.py`, or `xterm` if available) and check:
- New windows appear as columns in the current row, next to the previously focused one.
- `mod+h`/`mod+l` move focus between columns, scrolling the viewport when columns overflow the screen width.
- `mod+j`/`mod+k` switch rows instantly; opening a window while on the empty trailing row starts a new row and a further empty row appears after it.
- `mod+equal`/`mod+minus` cycle the focused column through the width presets.
- `mod+bracketleft`/`mod+bracketright` reorder columns within the row.
- `mod+shift+j`/`mod+shift+k` move the focused window into the row below/above.
- `mod+0` resets the focused column to half-width.

Kill the Xephyr/qtile processes when done (`kill %1 %2` or close the Xephyr window).

- [ ] **Step 7: Commit**

```bash
git add qtile/config.py
git commit -m "Wire ScrollingRows layout and keybindings into qtile config"
```
