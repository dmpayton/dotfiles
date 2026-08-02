# Scrolling Layout Navigation Shortcuts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add three niri-inspired commands to the `Scrolling` qtile layout — toggleable column-centering on focus, move-column-to-start/end, and row-wide bulk width resizing — with keybindings and layout-help integration.

**Architecture:** All three land as new `@expose_command()` methods on the existing `Scrolling` class in `qtile/scrolling.py`, following the exact patterns already used by its other commands (`grow_width`/`shrink_width` for width-cycling clamp logic, `shuffle_left`/`shuffle_right` for column reordering, `_scroll_into_view` for scroll-position math). `config.py` gets new `Key(...)` bindings and `layout_help.py`'s `COMMAND_CATEGORIES` gets new entries so the commands show up in the existing `mod+slash` help popup automatically.

**Tech Stack:** Python 3.14, qtile 0.36.0, pytest (via `qtile/.venv/bin/pytest`).

## Global Constraints

- `center_focused_column` defaults to `False` (edge-align, today's behavior, unchanged unless explicitly enabled).
- Width-preset clamping never wraps around — matches `grow_width`/`shrink_width`'s existing behavior exactly (no-op past either end of `WIDTH_PRESETS`).
- Every state-mutating command ends with `self._notify_change()` (existing layout-wide convention for the minimap popup's live-update wiring).
- Keybindings: `toggle_center_focus` → `mod+c`; `move_to_start` → `mod+shift+bracketleft`; `move_to_end` → `mod+shift+bracketright`; `bulk_grow_width` → `mod+control+equal`; `bulk_shrink_width` → `mod+control+minus`.
- All tests go in `qtile/test_scrolling.py`, using the file's existing `FakeWindow`/`FakeGroup`/`make_layout()`/`render()` helpers and `SCREEN = ScreenRect(0, 0, 1200, 800)` constant — no new test fixtures.
- Run tests via `cd qtile && .venv/bin/pytest test_scrolling.py -v` (and the full suite before considering the plan done: `.venv/bin/pytest test_scrolling.py test_layout_help.py test_calendar_popup.py test_minimap_popup.py -v`).

---

### Task 1: `center_focused_column` option + `toggle_center_focus`

**Files:**
- Modify: `qtile/scrolling.py:55-62` (`defaults` list), `qtile/scrolling.py:90-106` (`_scroll_into_view`), add new `@expose_command()` method near `up`/`down` (after line 315, before `_land_on_active_row`)
- Test: `qtile/test_scrolling.py`

**Interfaces:**
- Consumes: `Row.x_offset` (int), `Row.active_index` (int), `Column.pixel_width(screen_width)` (existing).
- Produces: `Scrolling.center_focused_column` (bool, `Configurable` default `False`); `Scrolling.toggle_center_focus() -> None` (`@expose_command()`). Later tasks don't depend on these, but keep the name exact — it's what gets bound in Task 4.

- [ ] **Step 1: Write the failing tests**

Add to `qtile/test_scrolling.py`:

```python
def test_scroll_into_view_edge_aligns_by_default():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)
    # Unchanged from today: edge-align scrolls just enough to bring the
    # active column (index 2, spanning 1200..1800) flush with the right
    # edge of the 1200px screen.
    assert layout.rows[0].x_offset == 600


def test_scroll_into_view_centers_the_active_column_when_enabled():
    layout = scrolling.Scrolling(center_focused_column=True)
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)
    # Column 2 spans 1200..1800 (600px wide); centering it in a 1200px
    # screen means the screen shows 900..2100, i.e. x_offset == 900.
    assert layout.rows[0].x_offset == 900


def test_centering_has_no_effect_when_the_row_already_fits_on_screen():
    layout = scrolling.Scrolling(center_focused_column=True)
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.shrink_width()
    layout.shrink_width()
    layout.focus(a)
    layout.shrink_width()
    layout.shrink_width()
    render(layout, [a, b])
    # Both columns at 1/3 width (400px each on a 1200px screen); total
    # 800px < screen width, so the row-fits-on-screen branch forces
    # x_offset back to 0 regardless of the centering calculation.
    assert layout.rows[0].x_offset == 0


def test_toggle_center_focus_flips_the_flag_and_rescrolls():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)
    assert layout.center_focused_column is False
    assert layout.rows[0].x_offset == 600

    layout.toggle_center_focus()
    render(layout, windows)

    assert layout.center_focused_column is True
    assert layout.rows[0].x_offset == 900

    layout.toggle_center_focus()
    render(layout, windows)

    assert layout.center_focused_column is False
    assert layout.rows[0].x_offset == 600
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -k "center" -v`
Expected: FAIL — `center_focused_column`/`toggle_center_focus` don't exist yet (`AttributeError`), and the edge-align test fails because `Scrolling()` with no args still edge-aligns today, so only that one test should currently pass while the others error.

- [ ] **Step 3: Add the `center_focused_column` default**

In `qtile/scrolling.py`, extend the `defaults` list (currently at lines 55-62):

```python
    defaults = [
        ("border_focus", "#0000ff", "Border colour(s) for the window when focused"),
        ("border_normal", "#000000", "Border colour(s) for the window when not focused"),
        ("border_width", 2, "Border width"),
        ("margin", 0, "Margin of the layout (int or list of ints [N E S W])"),
        ("default_width_fraction", DEFAULT_WIDTH_FRACTION, "Width fraction given to new columns"),
        ("width_presets", WIDTH_PRESETS, "Ordered width fractions cycled by grow_width/shrink_width"),
        ("center_focused_column", False, "Center the focused column in the screen instead of edge-aligning it"),
    ]
```

- [ ] **Step 4: Update `_scroll_into_view` to center when enabled**

Replace the existing method (`qtile/scrolling.py:90-106`):

```python
    def _scroll_into_view(self, row: Row) -> None:
        if self._screen_rect is None or not row.columns:
            row.x_offset = 0
            return
        screen_width = self._screen_rect.width
        left = sum(c.pixel_width(screen_width) for c in row.columns[: row.active_index])
        width = row.columns[row.active_index].pixel_width(screen_width)
        right = left + width
        if self.center_focused_column:
            row.x_offset = left + width // 2 - screen_width // 2
        elif left < row.x_offset:
            row.x_offset = left
        elif right > row.x_offset + screen_width:
            row.x_offset = right - screen_width
        total_width = sum(c.pixel_width(screen_width) for c in row.columns)
        if total_width > screen_width:
            row.x_offset = max(0, min(row.x_offset, total_width - screen_width))
        else:
            row.x_offset = 0
```

The only change is inserting the `if self.center_focused_column: ... elif ...` branch in place of the old bare `if`/`elif` pair — the clamp step below it (`total_width > screen_width` / `else`) is untouched, so centering still degrades to a clamped, valid offset on rows that don't fully fit, and to `0` on rows that do.

- [ ] **Step 5: Add `toggle_center_focus`**

Add after `down()` (currently ending at line 315) and before `_land_on_active_row`:

```python
    @expose_command()
    def toggle_center_focus(self) -> None:
        """Flip center_focused_column and immediately re-apply it to the
        active row's scroll position."""
        self.center_focused_column = not self.center_focused_column
        self._scroll_into_view(self.rows[self.active_row_index])
        self.group.layout_all()
        self._notify_change()
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -k "center" -v`
Expected: PASS (4 tests)

- [ ] **Step 7: Run the full scrolling test suite**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -v`
Expected: PASS (all tests, including the pre-existing ones — confirms the `_scroll_into_view` edit didn't change default behavior)

- [ ] **Step 8: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add center_focused_column option and toggle_center_focus command to Scrolling"
```

---

### Task 2: `move_to_start` / `move_to_end`

**Files:**
- Modify: `qtile/scrolling.py` — add new `@expose_command()` methods in the "Shuffle within row" section, after `shuffle_right` (currently ending at line 452)
- Test: `qtile/test_scrolling.py`

**Interfaces:**
- Consumes: `Row.columns` (list), `Row.active_index` (int) — same fields `shuffle_left`/`shuffle_right` already use.
- Produces: `Scrolling.move_to_start() -> None`, `Scrolling.move_to_end() -> None` (both `@expose_command()`). Bound in Task 4.

- [ ] **Step 1: Write the failing tests**

Add to `qtile/test_scrolling.py`:

```python
def test_move_to_start_moves_active_column_to_the_front():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(c)
    layout.move_to_start()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["c", "a", "b"]
    assert row.active_column.window is c
    assert row.active_index == 0


def test_move_to_end_moves_active_column_to_the_back():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(a)
    layout.move_to_end()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["b", "c", "a"]
    assert row.active_column.window is a
    assert row.active_index == 2


def test_move_to_start_is_a_noop_when_already_first():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    layout.move_to_start()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["a", "b"]
    assert row.active_index == 0


def test_move_to_end_is_a_noop_when_already_last():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(b)
    layout.move_to_end()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["a", "b"]
    assert row.active_index == 1


def test_move_to_start_and_end_are_noops_on_a_single_column_row():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.move_to_start()
    layout.move_to_end()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["a"]
    assert row.active_index == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -k "move_to" -v`
Expected: FAIL with `AttributeError: 'Scrolling' object has no attribute 'move_to_start'`

- [ ] **Step 3: Implement `move_to_start` and `move_to_end`**

Add to `qtile/scrolling.py`, in the "Shuffle within row" section, right after `shuffle_right` (after line 452):

```python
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
```

`idx <= 0` in `move_to_start` covers both "already at the front" (idx == 0) and "empty row" (idx defaults to 0 with no columns) in one guard; `idx >= len(row.columns) - 1` in `move_to_end` covers "already at the back" and "empty row" the same way (empty row: `len(row.columns) - 1 == -1`, and `idx` is `0`, so `0 >= -1` is `True`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -k "move_to" -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Run the full scrolling test suite**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -v`
Expected: PASS (all tests)

- [ ] **Step 6: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add move_to_start and move_to_end commands to Scrolling"
```

---

### Task 3: `bulk_grow_width` / `bulk_shrink_width`

**Files:**
- Modify: `qtile/scrolling.py` — add new `@expose_command()` methods in the "Width cycling" section, after `shrink_width` (currently ending at line 387), before `reset_width`
- Test: `qtile/test_scrolling.py`

**Interfaces:**
- Consumes: `Row.active_column` (`Column | None`), `Column.width_fraction` (float), `Column.pre_maximize_fraction` (`float | None`), `Scrolling.width_presets` (list[float]) — same fields `grow_width`/`shrink_width` already use.
- Produces: `Scrolling.bulk_grow_width() -> None`, `Scrolling.bulk_shrink_width() -> None` (both `@expose_command()`). Bound in Task 4.

- [ ] **Step 1: Write the failing tests**

Add to `qtile/test_scrolling.py`:

```python
def test_bulk_grow_width_resizes_every_column_in_the_row():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    layout.add_client(a)
    layout.add_client(b)
    layout.add_client(c)
    layout.focus(a)
    row = layout.rows[0]
    assert [col.width_fraction for col in row.columns] == [0.5, 0.5, 0.5]

    layout.bulk_grow_width()

    assert [col.width_fraction for col in row.columns] == [2 / 3, 2 / 3, 2 / 3]


def test_bulk_shrink_width_resizes_every_column_in_the_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]

    layout.bulk_shrink_width()

    assert [col.width_fraction for col in row.columns] == [1 / 3, 1 / 3]


def test_bulk_grow_width_clamps_at_the_top_preset_without_mutating_the_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]
    layout.grow_width()
    layout.grow_width()
    assert row.active_column.width_fraction == 1.0
    row.columns[1].width_fraction = 1 / 3  # distinct value, to prove it's untouched

    layout.bulk_grow_width()

    assert row.columns[0].width_fraction == 1.0
    assert row.columns[1].width_fraction == 1 / 3


def test_bulk_shrink_width_clamps_at_the_bottom_preset_without_mutating_the_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]
    layout.shrink_width()
    assert row.active_column.width_fraction == 1 / 3
    row.columns[1].width_fraction = 1.0  # distinct value, to prove it's untouched

    layout.bulk_shrink_width()

    assert row.columns[0].width_fraction == 1 / 3
    assert row.columns[1].width_fraction == 1.0


def test_bulk_resize_clears_pre_maximize_fraction_on_every_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]
    row.columns[1].pre_maximize_fraction = 0.5  # simulate b having been maximized

    layout.bulk_grow_width()

    assert row.columns[0].pre_maximize_fraction is None
    assert row.columns[1].pre_maximize_fraction is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -k "bulk" -v`
Expected: FAIL with `AttributeError: 'Scrolling' object has no attribute 'bulk_grow_width'`

- [ ] **Step 3: Implement `bulk_grow_width` and `bulk_shrink_width`**

Add to `qtile/scrolling.py`, in the "Width cycling" section, right after `shrink_width` (after line 387), before `reset_width`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -k "bulk" -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Run the full scrolling test suite**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py -v`
Expected: PASS (all tests)

- [ ] **Step 6: Commit**

```bash
git add qtile/scrolling.py qtile/test_scrolling.py
git commit -m "Add bulk_grow_width and bulk_shrink_width commands to Scrolling"
```

---

### Task 4: Keybindings and layout-help categorization

**Files:**
- Modify: `qtile/config.py` (append new `Key(...)` entries near the existing Scrolling-related keys)
- Modify: `qtile/layout_help.py:32-62` (`COMMAND_CATEGORIES` dict)
- Test: none new — this task is config wiring, verified by inspection and the existing `test_layout_help.py` suite (unaffected, since it uses fakes/stubs rather than the real `COMMAND_CATEGORIES` dict contents)

**Interfaces:**
- Consumes: `Scrolling.toggle_center_focus`, `Scrolling.move_to_start`, `Scrolling.move_to_end`, `Scrolling.bulk_grow_width`, `Scrolling.bulk_shrink_width` (all from Tasks 1-3, exact names as given).

- [ ] **Step 1: Add the keybindings**

In `qtile/config.py`, add near the existing Scrolling-related keys (e.g. after the `reset_width` binding, which is currently:
```python
    # Scrolling: reset focused column to its default width
    Key([mod], '0', lazy.layout.reset_width()),
```
):

```python
    # Scrolling: toggle centering the focused column instead of edge-aligning it
    Key([mod], 'c', lazy.layout.toggle_center_focus()),

    # Scrolling: move the focused column to the start/end of its row
    Key([mod, 'shift'], 'bracketleft', lazy.layout.move_to_start()),
    Key([mod, 'shift'], 'bracketright', lazy.layout.move_to_end()),

    # Scrolling: resize every column in the active row together
    Key([mod, 'control'], 'equal', lazy.layout.bulk_grow_width()),
    Key([mod, 'control'], 'minus', lazy.layout.bulk_shrink_width()),
```

- [ ] **Step 2: Verify no key conflicts**

Run: `cd qtile && grep -n "Key(\[mod\], 'c'\|Key(\[mod, 'shift'\], 'bracketleft'\|Key(\[mod, 'shift'\], 'bracketright'\|Key(\[mod, 'control'\], 'equal'\|Key(\[mod, 'control'\], 'minus'" config.py`
Expected: each pattern matches exactly once — the line just added. (`mod+control+bracketleft/right` is already used by `Matrix`'s `add`/`delete`, and `mod+control+Up/Down` by `VerticalTile`'s `grow`/`shrink` — neither collides with the `equal`/`minus`/`c`/`shift+bracket` combos used here.)

- [ ] **Step 3: Add layout-help categories**

In `qtile/layout_help.py`, extend `COMMAND_CATEGORIES` (currently at lines 32-62):

```python
COMMAND_CATEGORIES: dict[str, str] = {
    'left': 'Focus',
    'right': 'Focus',
    'up': 'Focus',
    'down': 'Focus',
    'next': 'Focus',
    'previous': 'Focus',
    'focus_first': 'Focus',
    'focus_last': 'Focus',
    'toggle_center_focus': 'Focus',

    'shuffle_left': 'Move / Reorder',
    'shuffle_right': 'Move / Reorder',
    'shuffle_up': 'Move / Reorder',
    'shuffle_down': 'Move / Reorder',
    'move_up': 'Move / Reorder',
    'move_down': 'Move / Reorder',
    'move_to_start': 'Move / Reorder',
    'move_to_end': 'Move / Reorder',

    'grow_width': 'Resize',
    'shrink_width': 'Resize',
    'reset_width': 'Resize',
    'grow': 'Resize',
    'shrink': 'Resize',
    'increase_ratio': 'Resize',
    'decrease_ratio': 'Resize',
    'increase_nmaster': 'Resize',
    'decrease_nmaster': 'Resize',
    'maximize': 'Resize',
    'normalize': 'Resize',
    'bulk_grow_width': 'Resize',
    'bulk_shrink_width': 'Resize',

    'add': 'Structure',
    'delete': 'Structure',
}
```

- [ ] **Step 4: Run the full test suite**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py test_layout_help.py test_calendar_popup.py test_minimap_popup.py -v`
Expected: PASS (all tests — this task doesn't add tests of its own, so this confirms nothing broke)

- [ ] **Step 5: Manual verification note**

This task's actual effect (new keys working, new entries appearing in the `mod+slash` help popup) can only be confirmed live via Xephyr, same as every other keybinding/popup change in this config — no automated test covers real X interaction. Note this in the task's completion report rather than skipping it silently.

- [ ] **Step 6: Commit**

```bash
git add qtile/config.py qtile/layout_help.py
git commit -m "Wire up keybindings and layout-help categories for new Scrolling commands"
```
