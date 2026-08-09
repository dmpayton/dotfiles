# Scrolling Layout Restart Persistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist each group's `Scrolling` layout row/column/width/focus structure across an in-session qtile restart (`mod+ctrl+r`), so it survives instead of every window being re-inserted in an arbitrary order.

**Architecture:** A new module, `qconfig/helpers/scrolling_state.py`, exposes `save_scrolling_state()` (subscribed to `hook.subscribe.restart`, dumps every group's `Scrolling` row/column structure to a JSON file) and `load_and_apply_scrolling_state()` (subscribed to `hook.subscribe.startup`, rebuilds each group's `Scrolling.rows` from that file). This mirrors the save-to-JSON/load-at-startup pattern `qconfig/helpers/screen_locks.py` already uses for screen locks.

**Tech Stack:** Python 3.14, qtile 0.36.0, pytest (run via `.venv/bin/pytest` from the `qtile/` directory).

## Global Constraints

- State file location: `~/.cache/qtile/scrolling_state.json` (same directory `screen_locks.py`'s `_STATE_FILE` uses).
- Window identity key: `window.wid` (the raw X11 window ID) — stable across a `mod+ctrl+r` restart since the underlying X window is never destroyed.
- Scope: `Scrolling` layout only, in-session restarts only (not full logout/reboot, not crash recovery — a crash serious enough to end the X session kills the terminals too).
- Saved JSON shape, keyed by group name:
  ```json
  {
    "<group-name>": {
      "active_row_index": 0,
      "rows": [
        {
          "active_index": 1,
          "columns": [
            {"wid": 12345, "width_fraction": 0.5},
            {"wid": 23456, "width_fraction": 0.5}
          ]
        }
      ]
    }
  }
  ```
- The trailing empty `Row()` `Scrolling` always keeps is never written to the file; `load_and_apply_scrolling_state` always re-appends a fresh one after rebuilding.
- A group removed from `config.py`'s `groups` list simply isn't in `qtile.groups` at the next save, so it disappears from the file with no explicit cleanup step.
- A saved group name no longer in `qtile.groups_map` at load time is skipped without error.
- A saved window ID no longer in `qtile.windows_map` at load time (closed between the save and the restart landing) is skipped without error.
- A missing or corrupt state file at load time is a silent no-op (same handling as `screen_locks.py`'s `load_screen_locks`).

---

### Task 1: `save_scrolling_state()`

**Files:**
- Create: `qconfig/helpers/scrolling_state.py`
- Test: `tests/test_scrolling_state.py`

**Interfaces:**
- Consumes: `qconfig.scrolling.Column`, `qconfig.scrolling.Row`, `qconfig.scrolling.Scrolling` (existing classes — `Column(window, width_fraction)`, `Row()` with a `.columns: list[Column]` and `.active_index: int`, `Scrolling` with `.rows: list[Row]` and `.active_row_index: int`, all already defined in `qconfig/scrolling.py`).
- Produces: `save_scrolling_state(*_args) -> None`, importable as `from qconfig.helpers.scrolling_state import save_scrolling_state`. Reads the live `qtile` object's `.groups` (each a `group` with `.name: str` and `.layouts: list`) and writes the JSON file described in Global Constraints to the module-level `_STATE_FILE` path. Also produces `_find_scrolling_layout(group)` (module-private helper — Task 2 reuses it) and the `_STATE_FILE` module constant, which tests monkeypatch to redirect writes into a temp directory.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_scrolling_state.py`:

```python
import json

from qconfig.helpers import scrolling_state
from qconfig.scrolling import Column, Row, Scrolling


class FakeWindow:
    def __init__(self, wid, name=""):
        self.wid = wid
        self.name = name or f"window-{wid}"

    def __repr__(self):
        return f"FakeWindow({self.wid!r})"


class FakeGroup:
    def __init__(self, name, layouts):
        self.name = name
        self.layouts = layouts
        self.focused = None
        self.focus_calls = []
        self.layout_all_calls = 0

    def focus(self, window, warp=True):
        self.focused = window
        self.focus_calls.append((window, warp))

    def layout_all(self):
        self.layout_all_calls += 1


class FakeQtile:
    def __init__(self, groups):
        self.groups = groups
        self.groups_map = {g.name: g for g in groups}
        self.windows_map = {}


def make_scrolling_with_rows(rows_spec):
    """rows_spec: list of rows, each a list of (wid, width_fraction)
    tuples. Builds a real Scrolling instance with those rows (plus the
    trailing empty row Scrolling always keeps) and a dict of
    wid -> FakeWindow it used."""
    layout = Scrolling()
    windows = {}
    rows = []
    for row_spec in rows_spec:
        row = Row()
        for wid, fraction in row_spec:
            window = FakeWindow(wid)
            windows[wid] = window
            row.columns.append(Column(window, fraction))
        rows.append(row)
    rows.append(Row())
    layout.rows = rows
    return layout, windows


def test_save_scrolling_state_writes_rows_columns_and_active_indices(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([
        [(100, 0.5), (200, 0.5)],
        [(300, 1.0)],
    ])
    layout.rows[0].active_index = 1
    layout.rows[1].active_index = 0
    layout.active_row_index = 1

    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))

    scrolling_state.save_scrolling_state()

    with open(tmp_path / "state.json") as f:
        saved = json.load(f)

    assert saved == {
        "sjvair": {
            "active_row_index": 1,
            "rows": [
                {
                    "active_index": 1,
                    "columns": [
                        {"wid": 100, "width_fraction": 0.5},
                        {"wid": 200, "width_fraction": 0.5},
                    ],
                },
                {
                    "active_index": 0,
                    "columns": [{"wid": 300, "width_fraction": 1.0}],
                },
            ],
        }
    }


def test_save_scrolling_state_skips_groups_without_a_scrolling_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    group = FakeGroup("chat", layouts=[object()])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))

    scrolling_state.save_scrolling_state()

    with open(tmp_path / "state.json") as f:
        saved = json.load(f)

    assert saved == {}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/pytest tests/test_scrolling_state.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'qconfig.helpers.scrolling_state'`

- [ ] **Step 3: Write the implementation**

Create `qconfig/helpers/scrolling_state.py`:

```python
"""
Persist the Scrolling layout's row/column structure -- which windows are
grouped into which row, their order, their widths, and which one is
focused -- across an in-session qtile restart (mod+ctrl+r).

qtile's own restart mechanism (os.execv-based; the WM process re-execs in
place, so the X server and every window survive untouched) restores which
group is on which screen and which layout type each group uses, but
nothing about a layout's own internal state. Scrolling would otherwise
lose its row/column arrangement on every restart, re-inserting each
surviving window in whatever order qtile happens to re-manage them in.

State is saved right before an intentional restart (hook.subscribe.restart
fires at the top of Qtile.restart(), before any teardown, so every group,
layout, and window is still alive) and reapplied at startup
(hook.subscribe.startup) -- the same save-to-JSON/load-at-startup shape
qconfig/helpers/screen_locks.py already uses for screen locks. Keyed by
group name and window ID (the raw X11 window ID, stable across a
mod+ctrl+r restart since the underlying X window is never destroyed).
"""

import json
import os

from libqtile import qtile

from qconfig.scrolling import Column, Row, Scrolling

_STATE_FILE = os.path.expanduser("~/.cache/qtile/scrolling_state.json")


def _find_scrolling_layout(group):
    for layout in group.layouts:
        if isinstance(layout, Scrolling):
            return layout
    return None


def save_scrolling_state(*_args):
    state = {}
    for group in qtile.groups:
        layout = _find_scrolling_layout(group)
        if layout is None:
            continue
        rows = [row for row in layout.rows if row.columns]
        state[group.name] = {
            "active_row_index": layout.active_row_index,
            "rows": [
                {
                    "active_index": row.active_index,
                    "columns": [
                        {"wid": col.window.wid, "width_fraction": col.width_fraction}
                        for col in row.columns
                    ],
                }
                for row in rows
            ],
        }
    os.makedirs(os.path.dirname(_STATE_FILE), exist_ok=True)
    with open(_STATE_FILE, "w") as f:
        json.dump(state, f)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/pytest tests/test_scrolling_state.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add qconfig/helpers/scrolling_state.py tests/test_scrolling_state.py
git commit -m "Add save_scrolling_state for restart persistence"
```

---

### Task 2: `load_and_apply_scrolling_state()`

**Files:**
- Modify: `qconfig/helpers/scrolling_state.py`
- Test: `tests/test_scrolling_state.py`

**Interfaces:**
- Consumes: `_find_scrolling_layout`, `_STATE_FILE`, and the JSON shape produced by `save_scrolling_state` from Task 1. `qconfig.scrolling.Row`/`Column`/`Scrolling` as in Task 1.
- Produces: `load_and_apply_scrolling_state(*_args) -> None`, importable as `from qconfig.helpers.scrolling_state import load_and_apply_scrolling_state`. Reads `qtile.groups_map` (dict of group name -> group) and `qtile.windows_map` (dict of wid -> window) to rebuild each saved group's `Scrolling.rows`, restore `active_row_index`, and call `group.focus(window, warp=False)` + `group.layout_all()`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_scrolling_state.py`:

```python
def test_load_and_apply_scrolling_state_round_trips_through_save(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    # "Before restart": build the real state and save it.
    layout, _ = make_scrolling_with_rows([
        [(100, 0.5), (200, 0.5)],
        [(300, 1.0)],
    ])
    layout.rows[0].active_index = 1
    layout.rows[1].active_index = 0
    layout.active_row_index = 1
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    # "After restart": a fresh Scrolling instance and fresh (but
    # same-wid) window objects, as if qtile just re-managed the
    # surviving X11 windows in some arbitrary order.
    new_layout = Scrolling()
    new_windows = {wid: FakeWindow(wid) for wid in (100, 200, 300)}
    new_group = FakeGroup("sjvair", layouts=[new_layout])
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = new_windows
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    assert [col.window.wid for col in new_layout.rows[0].columns] == [100, 200]
    assert [col.width_fraction for col in new_layout.rows[0].columns] == [0.5, 0.5]
    assert new_layout.rows[0].active_index == 1
    assert [col.window.wid for col in new_layout.rows[1].columns] == [300]
    assert new_layout.rows[1].active_index == 0
    assert new_layout.active_row_index == 1
    assert new_layout.rows[-1].columns == []  # trailing empty row preserved
    assert new_group.focused is new_windows[300]
    assert new_group.focus_calls == [(new_windows[300], False)]
    assert new_group.layout_all_calls == 1


def test_load_and_apply_scrolling_state_skips_a_window_that_no_longer_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([[(100, 0.5), (200, 0.5)]])
    layout.active_row_index = 0
    layout.rows[0].active_index = 0
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    # Window 200 closed before the restart landed -- only 100 survives.
    new_layout = Scrolling()
    new_group = FakeGroup("sjvair", layouts=[new_layout])
    fake_qtile = FakeQtile([new_group])
    fake_qtile.windows_map = {100: FakeWindow(100)}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()

    assert [col.window.wid for col in new_layout.rows[0].columns] == [100]
    assert new_layout.rows[0].active_index == 0


def test_load_and_apply_scrolling_state_skips_a_group_removed_from_config(tmp_path, monkeypatch):
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(tmp_path / "state.json"))

    layout, _ = make_scrolling_with_rows([[(100, 0.5)]])
    group = FakeGroup("old-project", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))
    scrolling_state.save_scrolling_state()

    # "old-project" no longer exists after a config edit -- only an
    # unrelated group is present now.
    other_layout = Scrolling()
    other_group = FakeGroup("new-project", layouts=[other_layout])
    fake_qtile = FakeQtile([other_group])
    fake_qtile.windows_map = {100: FakeWindow(100)}
    monkeypatch.setattr(scrolling_state, "qtile", fake_qtile)

    scrolling_state.load_and_apply_scrolling_state()  # must not raise

    assert len(other_layout.rows) == 1
    assert other_layout.rows[0].columns == []
    assert other_group.focus_calls == []
    assert other_group.layout_all_calls == 0


def test_load_and_apply_scrolling_state_is_a_noop_when_file_is_missing_or_corrupt(tmp_path, monkeypatch):
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(scrolling_state, "_STATE_FILE", str(state_file))

    layout = Scrolling()
    group = FakeGroup("sjvair", layouts=[layout])
    monkeypatch.setattr(scrolling_state, "qtile", FakeQtile([group]))

    scrolling_state.load_and_apply_scrolling_state()  # file missing entirely
    assert len(layout.rows) == 1 and layout.rows[0].columns == []

    state_file.write_text("{not valid json")
    scrolling_state.load_and_apply_scrolling_state()  # corrupt file
    assert len(layout.rows) == 1 and layout.rows[0].columns == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/pytest tests/test_scrolling_state.py -v`
Expected: FAIL — `AttributeError: module 'qconfig.helpers.scrolling_state' has no attribute 'load_and_apply_scrolling_state'` on the four new tests; the two Task 1 tests still pass.

- [ ] **Step 3: Write the implementation**

Append to `qconfig/helpers/scrolling_state.py`:

```python
def load_and_apply_scrolling_state(*_args):
    try:
        with open(_STATE_FILE) as f:
            saved = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return

    for group_name, group_state in saved.items():
        group = qtile.groups_map.get(group_name)
        if group is None:
            continue
        layout = _find_scrolling_layout(group)
        if layout is None:
            continue

        rows = []
        new_active_row_index = None
        for i, row_state in enumerate(group_state["rows"]):
            row = Row()
            for col_state in row_state["columns"]:
                window = qtile.windows_map.get(col_state["wid"])
                if window is None:
                    continue
                row.columns.append(Column(window, col_state["width_fraction"]))
            if not row.columns:
                continue
            row.active_index = max(0, min(row_state["active_index"], len(row.columns) - 1))
            if i == group_state["active_row_index"]:
                new_active_row_index = len(rows)
            rows.append(row)

        if not rows:
            continue
        rows.append(Row())
        layout.rows = rows
        if new_active_row_index is None:
            # The originally-active row lost every one of its windows --
            # fall back to the last surviving content row.
            new_active_row_index = len(rows) - 2
        layout.active_row_index = max(0, min(new_active_row_index, len(rows) - 1))

        active_row = layout.rows[layout.active_row_index]
        focus_window = None
        if active_row.columns:
            focus_window = active_row.columns[active_row.active_index].window

        if focus_window is not None:
            group.focus(focus_window, warp=False)
        group.layout_all()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/pytest tests/test_scrolling_state.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/pytest -q`
Expected: all tests pass, no regressions.

- [ ] **Step 6: Commit**

```bash
git add qconfig/helpers/scrolling_state.py tests/test_scrolling_state.py
git commit -m "Add load_and_apply_scrolling_state for restart persistence"
```

---

### Task 3: Wire the hooks into `config.py`

**Files:**
- Modify: `config.py:18-24` (import block), `config.py:65-67` (startup hooks block)

**Interfaces:**
- Consumes: `save_scrolling_state` and `load_and_apply_scrolling_state` from Task 1/2, `hook.subscribe.restart` and `hook.subscribe.startup` (both already imported into `config.py` via `from libqtile import bar, hook, layout, qtile` at the top).
- Produces: nothing further downstream — this is the final task.

- [ ] **Step 1: Add the import**

In `config.py`, the import block currently reads (lines 18-24):

```python
from qconfig.helpers.screen_locks import (
    enforce_screen_locks, load_screen_locks, make_lock_rule, next_group_skip_locked,
    prev_group_skip_locked, toggle_screen_lock,
)
from qconfig.helpers.screens import move_window_to_next_screen, move_window_to_prev_screen
from qconfig.scrolling import Scrolling
from qconfig.helpers.sticky import toggle_sticky_windows
```

Add the new import right after the `screen_locks` import block:

```python
from qconfig.helpers.screen_locks import (
    enforce_screen_locks, load_screen_locks, make_lock_rule, next_group_skip_locked,
    prev_group_skip_locked, toggle_screen_lock,
)
from qconfig.helpers.scrolling_state import load_and_apply_scrolling_state, save_scrolling_state
from qconfig.helpers.screens import move_window_to_next_screen, move_window_to_prev_screen
from qconfig.scrolling import Scrolling
from qconfig.helpers.sticky import toggle_sticky_windows
```

- [ ] **Step 2: Wire the hooks**

In `config.py`, the startup-hooks block currently reads (lines 65-67):

```python
@hook.subscribe.startup
def _load_screen_locks():
    load_screen_locks()
```

Add the restart-save subscription and a matching startup-load subscription right after it:

```python
@hook.subscribe.startup
def _load_screen_locks():
    load_screen_locks()


hook.subscribe.restart(save_scrolling_state)


@hook.subscribe.startup
def _load_scrolling_state():
    load_and_apply_scrolling_state()
```

- [ ] **Step 3: Verify config.py still imports cleanly**

Run: `.venv/bin/python3 -c "import config"`
Expected: no output, exit code 0 (matches the existing convention this session has used after every `config.py` edit).

- [ ] **Step 4: Run the full test suite**

Run: `.venv/bin/pytest -q`
Expected: all tests pass, no regressions.

- [ ] **Step 5: Commit**

```bash
git add config.py
git commit -m "Wire Scrolling layout restart persistence into config.py"
```

- [ ] **Step 6: Manual smoke test (not automated -- requires a live qtile session)**

Restart qtile (`mod+ctrl+r`). Confirm each group's rows/columns/widths/focus look the same as before the restart. This is the real-world validation the automated tests above can't cover, since `hook.subscribe.restart`/`hook.subscribe.startup` only fire inside a real qtile process.
