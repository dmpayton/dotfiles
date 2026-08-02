# qconfig Package Reorganization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move `qtile/`'s ~16 flat implementation modules and their tests into a `qconfig` package (with `popups/`, `widgets/`, `helpers/` subpackages) and a mirrored `tests/` tree, with three renames, and no behavior changes.

**Architecture:** Pure move-and-reimport, staged in dependency order so each task ends with its own moved tests passing: base modules with no internal qconfig deps first (Task 1), then popups which depend on them (Task 2), then widgets/helpers which have no tests to gate on (Task 3), then `config.py` last since it depends on everything (Task 4).

**Tech Stack:** Python 3.14, qtile 0.36.0, pytest (via `qtile/.venv/bin/pytest`), git.

## Global Constraints

- No behavior changes to any module's logic — every edit is either a `git mv` or an import-line change. If a step ever requires touching non-import code to make something work, stop and treat that as a plan defect, not something to paper over.
- Renames (exact, from the spec): `calendar_popup.py` → `qconfig/popups/calendar.py`; `minimap_popup.py` → `qconfig/popups/scrolling_minimap.py`; `custom_widgets.py` → `qconfig/widgets/deadline.py`; `test_calendar_popup.py` → `tests/popups/test_calendar.py`; `test_minimap_popup.py` → `tests/popups/test_scrolling_minimap.py`. Every other module keeps its filename, only its directory changes.
- Test files alias their import so the rest of the file body needs no changes: `from qconfig.popups import calendar as calendar_popup` (old bare name preserved as the local alias), not `from qconfig.popups.calendar import *` or renaming every reference in the file body.
- `__init__.py` files are empty — no re-exports.
- Add an empty `qtile/conftest.py` to explicitly pin pytest's rootdir to `qtile/` (no `pytest.ini`/`pyproject.toml` exists today).
- Use `git mv` for every file relocation (preserves history), never `cp` + delete.
- Run tests via `cd qtile && .venv/bin/pytest <path>`.
- Final success criterion (checked at the end of Task 4): `cd qtile && .venv/bin/pytest` passes with the same test count as before the reorg, and `cd qtile && .venv/bin/python3 -c "import config"` succeeds without `ImportError`.

---

### Task 1: Base layer — `themes.py`, `variables.py`, `scrolling.py`

**Files:**
- Move: `qtile/themes.py` → `qtile/qconfig/themes.py`
- Move: `qtile/variables.py` → `qtile/qconfig/variables.py`
- Move: `qtile/scrolling.py` → `qtile/qconfig/scrolling.py`
- Move: `qtile/test_scrolling.py` → `qtile/tests/test_scrolling.py`
- Create: `qtile/qconfig/__init__.py` (empty)
- Create: `qtile/tests/__init__.py` (empty)
- Create: `qtile/conftest.py` (empty)

**Interfaces:**
- Produces: `qconfig.themes.cyberpunk`, `qconfig.variables.theme` (and every other name `variables.py` currently defines, unchanged), `qconfig.scrolling.Scrolling`, `qconfig.scrolling.WIDTH_PRESETS`, `qconfig.scrolling.DEFAULT_WIDTH_FRACTION` — all consumed by Task 2 and Task 4.

- [ ] **Step 1: Create the package skeleton**

```bash
cd qtile
mkdir -p qconfig tests
touch qconfig/__init__.py tests/__init__.py conftest.py
```

- [ ] **Step 2: Move the three base files**

```bash
git mv themes.py qconfig/themes.py
git mv variables.py qconfig/variables.py
git mv scrolling.py qconfig/scrolling.py
git mv test_scrolling.py tests/test_scrolling.py
```

- [ ] **Step 3: Update `variables.py`'s internal import**

In `qtile/qconfig/variables.py`, change:

```python
from themes import cyberpunk as theme
```

to:

```python
from qconfig.themes import cyberpunk as theme
```

`themes.py` itself has no internal imports to update (only `guess_terminal` from `libqtile.utils`, unaffected) — no change needed there. `scrolling.py` has no internal (qconfig) imports at all — no change needed there either.

- [ ] **Step 4: Update `tests/test_scrolling.py`'s import**

Change:

```python
import scrolling
```

to:

```python
from qconfig import scrolling
```

(This already produces a local name `scrolling` matching every existing `scrolling.X` reference in the file body — no further changes needed in that file.)

- [ ] **Step 5: Run the moved test to verify it passes**

Run: `cd qtile && .venv/bin/pytest tests/test_scrolling.py -v`
Expected: 69 tests, all PASS, no import errors (matches `test_scrolling.py`'s current pre-move count).

- [ ] **Step 6: Commit**

```bash
git add qconfig/__init__.py qconfig/themes.py qconfig/variables.py qconfig/scrolling.py \
        tests/__init__.py tests/test_scrolling.py conftest.py
git commit -m "Move themes, variables, and scrolling into the qconfig package"
```

---

### Task 2: Popups — `calendar.py`, `scrolling_minimap.py`, `layout_help.py`

**Files:**
- Move: `qtile/calendar_popup.py` → `qtile/qconfig/popups/calendar.py`
- Move: `qtile/minimap_popup.py` → `qtile/qconfig/popups/scrolling_minimap.py`
- Move: `qtile/layout_help.py` → `qtile/qconfig/popups/layout_help.py`
- Move: `qtile/test_calendar_popup.py` → `qtile/tests/popups/test_calendar.py`
- Move: `qtile/test_minimap_popup.py` → `qtile/tests/popups/test_scrolling_minimap.py`
- Move: `qtile/test_layout_help.py` → `qtile/tests/popups/test_layout_help.py`
- Create: `qtile/qconfig/popups/__init__.py` (empty)
- Create: `qtile/tests/popups/__init__.py` (empty)

**Interfaces:**
- Consumes: `qconfig.variables.theme` and `qconfig.scrolling.Scrolling` from Task 1.
- Produces: `qconfig.popups.calendar.make_show_calendar`, `qconfig.popups.scrolling_minimap.make_show_minimap`, `qconfig.popups.layout_help.make_show_layout_help` — all consumed by Task 4.

- [ ] **Step 1: Create the popups package skeleton**

```bash
cd qtile
mkdir -p qconfig/popups tests/popups
touch qconfig/popups/__init__.py tests/popups/__init__.py
```

- [ ] **Step 2: Move the three popup modules and their tests**

```bash
git mv calendar_popup.py qconfig/popups/calendar.py
git mv minimap_popup.py qconfig/popups/scrolling_minimap.py
git mv layout_help.py qconfig/popups/layout_help.py
git mv test_calendar_popup.py tests/popups/test_calendar.py
git mv test_minimap_popup.py tests/popups/test_scrolling_minimap.py
git mv test_layout_help.py tests/popups/test_layout_help.py
```

- [ ] **Step 3: Update `qconfig/popups/calendar.py`'s internal import**

Change:

```python
from variables import theme
```

to:

```python
from qconfig.variables import theme
```

- [ ] **Step 4: Update `qconfig/popups/scrolling_minimap.py`'s internal imports**

Change:

```python
from scrolling import Scrolling
```

to:

```python
from qconfig.scrolling import Scrolling
```

and change:

```python
from variables import theme
```

to:

```python
from qconfig.variables import theme
```

(Both lines exist in this file — one near the top, one further down near its other `libqtile`/`qtile_extras` imports — update both occurrences.)

- [ ] **Step 5: Update `qconfig/popups/layout_help.py`'s internal import**

Change:

```python
from variables import theme
```

to:

```python
from qconfig.variables import theme
```

- [ ] **Step 6: Update `tests/popups/test_calendar.py`'s internal import**

Change:

```python
import calendar_popup
```

to:

```python
from qconfig.popups import calendar as calendar_popup
```

- [ ] **Step 7: Update `tests/popups/test_scrolling_minimap.py`'s internal imports**

Change:

```python
import minimap_popup
import scrolling
```

to:

```python
from qconfig.popups import scrolling_minimap as minimap_popup
from qconfig import scrolling
```

- [ ] **Step 8: Update `tests/popups/test_layout_help.py`'s internal imports**

Change:

```python
import layout_help
from layout_help import _build_popup, _group_by_category
```

to:

```python
from qconfig.popups import layout_help
from qconfig.popups.layout_help import _build_popup, _group_by_category
```

- [ ] **Step 9: Run the moved popup tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest tests/popups/ -v`
Expected: 64 tests, all PASS, no import errors (24 from `test_calendar.py` + 27 from `test_scrolling_minimap.py` + 13 from `test_layout_help.py`, matching their current pre-move counts).

- [ ] **Step 10: Run the full suite so far**

Run: `cd qtile && .venv/bin/pytest tests/ -v`
Expected: 69 (Task 1) + 64 (this task) = 133 tests, all PASS.

- [ ] **Step 11: Commit**

```bash
git add qconfig/popups/ tests/popups/
git commit -m "Move calendar, scrolling_minimap, and layout_help popups into qconfig.popups"
```

---

### Task 3: Widgets and helpers

**Files:**
- Move: `qtile/custom_widgets.py` → `qtile/qconfig/widgets/deadline.py`
- Move: `qtile/screens.py` → `qtile/qconfig/helpers/screens.py`
- Move: `qtile/screen_locks.py` → `qtile/qconfig/helpers/screen_locks.py`
- Move: `qtile/mouse_screen_focus.py` → `qtile/qconfig/helpers/mouse_screen_focus.py`
- Move: `qtile/kitty_scaling.py` → `qtile/qconfig/helpers/kitty_scaling.py`
- Move: `qtile/identify_monitor.py` → `qtile/qconfig/helpers/identify_monitor.py`
- Move: `qtile/sticky.py` → `qtile/qconfig/helpers/sticky.py`
- Create: `qtile/qconfig/widgets/__init__.py` (empty)
- Create: `qtile/qconfig/helpers/__init__.py` (empty)

**Interfaces:**
- Produces: `qconfig.widgets.deadline.Deadline`, `qconfig.helpers.screens.move_window_to_next_screen`,
  `qconfig.helpers.screens.move_window_to_prev_screen`,
  `qconfig.helpers.screen_locks.enforce_screen_locks`,
  `qconfig.helpers.screen_locks.load_screen_locks`,
  `qconfig.helpers.screen_locks.make_lock_rule`,
  `qconfig.helpers.screen_locks.toggle_screen_lock`,
  `qconfig.helpers.mouse_screen_focus.start_screen_follows_mouse`,
  `qconfig.helpers.kitty_scaling.rescale_all_screens`,
  `qconfig.helpers.kitty_scaling.spawn_scaled_terminal`,
  `qconfig.helpers.sticky.toggle_sticky_windows` — all consumed by Task 4.
  `qconfig.helpers.identify_monitor` is a standalone script, not imported by
  anything.

**No tests exist for any of these modules today** — this task's verification is an import sanity check, not pytest.

- [ ] **Step 1: Create the widgets and helpers package skeletons**

```bash
cd qtile
mkdir -p qconfig/widgets qconfig/helpers
touch qconfig/widgets/__init__.py qconfig/helpers/__init__.py
```

- [ ] **Step 2: Move the widget module**

```bash
git mv custom_widgets.py qconfig/widgets/deadline.py
```

`custom_widgets.py` has no internal (qconfig) imports (only `datetime`,
`libqtile.bar`, `libqtile.widget.base`) — no import-line changes needed in
this file.

- [ ] **Step 3: Move the six helper modules**

```bash
git mv screens.py qconfig/helpers/screens.py
git mv screen_locks.py qconfig/helpers/screen_locks.py
git mv mouse_screen_focus.py qconfig/helpers/mouse_screen_focus.py
git mv kitty_scaling.py qconfig/helpers/kitty_scaling.py
git mv identify_monitor.py qconfig/helpers/identify_monitor.py
git mv sticky.py qconfig/helpers/sticky.py
```

- [ ] **Step 4: Update `qconfig/helpers/identify_monitor.py`'s internal import**

This is the only one of the six with an internal (qconfig) import. Change:

```python
from kitty_scaling import _parse_xrandr_edids
```

to:

```python
from qconfig.helpers.kitty_scaling import _parse_xrandr_edids
```

The other five helper modules (`screens.py`, `screen_locks.py`,
`mouse_screen_focus.py`, `kitty_scaling.py`, `sticky.py`) only import from
`libqtile` and stdlib (`json`, `os`, `subprocess`, `hashlib`, `re`) — no
import-line changes needed in any of them.

- [ ] **Step 5: Verify every moved module still imports cleanly**

Run, from `qtile/`:

```bash
.venv/bin/python3 -c "
import sys
sys.path.insert(0, '.')
from qconfig.widgets import deadline
from qconfig.helpers import screens, screen_locks, mouse_screen_focus, kitty_scaling, identify_monitor, sticky
print('all imports OK')
"
```

Expected: prints `all imports OK` with no `ImportError`/`ModuleNotFoundError`.

- [ ] **Step 6: Commit**

```bash
git add qconfig/widgets/ qconfig/helpers/
git commit -m "Move custom widgets and standalone helpers into qconfig.widgets/qconfig.helpers"
```

---

### Task 4: Update `config.py` and final verification

**Files:**
- Modify: `qtile/config.py:13-22` (the block of internal imports)

**Interfaces:**
- Consumes: every name produced by Tasks 1-3.

- [ ] **Step 1: Update `config.py`'s internal import block**

In `qtile/config.py`, the current internal-import block (lines 13-22) is:

```python
from calendar_popup import make_show_calendar
from kitty_scaling import rescale_all_screens, spawn_scaled_terminal
from layout_help import make_show_layout_help
from minimap_popup import make_show_minimap
from mouse_screen_focus import start_screen_follows_mouse
from screen_locks import enforce_screen_locks, load_screen_locks, make_lock_rule, toggle_screen_lock
from screens import move_window_to_next_screen, move_window_to_prev_screen
from scrolling import Scrolling
from sticky import toggle_sticky_windows
from variables import *
```

Replace it with:

```python
from qconfig.popups.calendar import make_show_calendar
from qconfig.helpers.kitty_scaling import rescale_all_screens, spawn_scaled_terminal
from qconfig.popups.layout_help import make_show_layout_help
from qconfig.popups.scrolling_minimap import make_show_minimap
from qconfig.helpers.mouse_screen_focus import start_screen_follows_mouse
from qconfig.helpers.screen_locks import enforce_screen_locks, load_screen_locks, make_lock_rule, toggle_screen_lock
from qconfig.helpers.screens import move_window_to_next_screen, move_window_to_prev_screen
from qconfig.scrolling import Scrolling
from qconfig.helpers.sticky import toggle_sticky_windows
from qconfig.variables import *
```

Every name used elsewhere in `config.py` (`theme`, `mod`, `layout_defaults`,
etc., all coming from `variables import *`) is unaffected by this change,
since `qconfig.variables` exports the exact same names `variables.py`
always did — only the module path changed.

- [ ] **Step 2: Verify `config.py` imports cleanly**

Run: `cd qtile && .venv/bin/python3 -c "import config"`
Expected: no output, exit code 0 — no `ImportError`/`ModuleNotFoundError`.
(qtile itself will fail to fully initialize outside a real X session — that's
expected and fine; a clean `ImportError`-free import is the actual bar here.)

- [ ] **Step 3: Run the complete test suite**

Run: `cd qtile && .venv/bin/pytest tests/ -v`
Expected: 133 tests, all PASS — matching the pre-reorg suite's total
(69 + 24 + 27 + 13 = 133, the exact count of the current flat-layout suite
before this plan's first commit). Any mismatch is a real regression to
investigate, not a number to paper over.

- [ ] **Step 4: Verify no flat top-level modules remain**

Run: `cd qtile && ls *.py`
Expected: only `config.py` and `conftest.py` remain at the top level — every
other module has moved under `qconfig/` or `tests/`.

- [ ] **Step 5: Commit**

```bash
git add config.py
git commit -m "Update config.py imports for the qconfig package reorganization"
```
