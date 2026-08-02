# qconfig Package Reorganization — Design

## Purpose

`qtile/`'s ~16 implementation modules currently sit flat alongside
`config.py` and their test files, with no grouping by responsibility. This
is a pure structural reorganization — no behavior changes — into a
`qconfig` package with subpackages for the categories that already have (or
are expected to grow) multiple members: popups, widgets, helpers. `scrolling.py`
(the only layout) stays flat until a second layout exists (YAGNI).

## Target Structure

```
qtile/
├── config.py                          # unchanged location and responsibility
├── qconfig/
│   ├── __init__.py                    # empty
│   ├── variables.py                   # unchanged, moved
│   ├── themes.py                      # unchanged, moved
│   ├── scrolling.py                   # unchanged, moved -- flat (one layout)
│   ├── popups/
│   │   ├── __init__.py                # empty
│   │   ├── calendar.py                # was calendar_popup.py
│   │   ├── scrolling_minimap.py       # was minimap_popup.py
│   │   └── layout_help.py             # unchanged filename
│   ├── widgets/
│   │   ├── __init__.py                # empty
│   │   └── deadline.py                # was custom_widgets.py (Deadline class only)
│   └── helpers/
│       ├── __init__.py                # empty
│       ├── screens.py
│       ├── screen_locks.py
│       ├── mouse_screen_focus.py
│       ├── kitty_scaling.py
│       ├── identify_monitor.py
│       └── sticky.py
├── tests/
│   ├── __init__.py                    # empty
│   ├── test_scrolling.py              # was test_scrolling.py (flat, mirrors qconfig/scrolling.py)
│   └── popups/
│       ├── __init__.py                # empty
│       ├── test_calendar.py           # was test_calendar_popup.py
│       ├── test_scrolling_minimap.py  # was test_minimap_popup.py
│       └── test_layout_help.py        # unchanged filename
├── icons/                             # untouched
└── docs/                              # untouched
```

`widgets/` and `helpers/` have no test files today, so no
`tests/widgets/`/`tests/helpers/` directories are created — added later if
tests for those modules appear.

## Renames

- `calendar_popup.py` → `qconfig/popups/calendar.py`
- `minimap_popup.py` → `qconfig/popups/scrolling_minimap.py`
- `custom_widgets.py` → `qconfig/widgets/deadline.py` (module holds only the
  `Deadline` widget class today, so the filename names the one thing it is)
- `test_calendar_popup.py` → `tests/popups/test_calendar.py`
- `test_minimap_popup.py` → `tests/popups/test_scrolling_minimap.py`
- Every other module keeps its filename, only its directory changes.

## Import Changes

Every module's own internal imports of the moved files update to their new
package paths. Examples:

- `config.py`: `from calendar_popup import make_show_calendar` →
  `from qconfig.popups.calendar import make_show_calendar`; similarly for
  `scrolling_minimap`, `layout_help`, `scrolling`, `variables`, `themes`,
  and every `helpers`/`widgets` module.
- `qconfig/popups/calendar.py`: `from variables import theme` →
  `from qconfig.variables import theme`.
- `qconfig/popups/scrolling_minimap.py`: `from scrolling import Scrolling` →
  `from qconfig.scrolling import Scrolling`.
- Test files: `import calendar_popup` → `from qconfig.popups import calendar as calendar_popup`
  (aliased to the old bare name so the rest of each test file's body —
  every `calendar_popup.something()` reference — stays completely
  unchanged; only the import line itself changes). Same pattern for every
  other renamed/moved module a test file imports.
- `__init__.py` files stay empty — no re-exports. Every import names the
  concrete module path, the same shape as today's flat imports, just with
  the package prefix added.

## Test Collection

No `pytest.ini`/`pyproject.toml`/`conftest.py` exists today (pytest runs
with defaults, invoked as `cd qtile && .venv/bin/pytest`). Add an empty
`qtile/conftest.py` to explicitly pin pytest's rootdir to `qtile/`, since
`qtile/` has no `__init__.py` of its own and needs to be the directory
pytest's default (`prepend`) import mode inserts onto `sys.path` for
`qconfig.*`-style absolute imports to resolve from test files under
`tests/`. This is a cheap, explicit pin rather than relying on inference.

The established test invocation pattern changes from listing individual
top-level files (e.g. `.venv/bin/pytest test_scrolling.py test_layout_help.py ...`)
to pointing at the `tests/` directory (e.g. `.venv/bin/pytest tests/` or
just `.venv/bin/pytest` from `qtile/`, which collects everything under it).

## Non-Goals

- No behavior changes to any module — this is a pure move-and-reimport.
- No new abstractions, re-exports, or `__all__` lists introduced.
- `docs/` and `icons/` are untouched.
- `identify_monitor.py` remains a standalone script (run manually, not
  imported by `config.py`) — it moves into `helpers/` for discoverability
  but isn't wired into anything.

## Testing

Every existing test's assertions and behavior stay identical — only their
file location and the module-under-test's import line change. Full success
criterion: `cd qtile && .venv/bin/pytest` (or `pytest tests/`) passes with
the same test count and pass/fail results as before the reorg, and
`python3 -c "import config"` (or an equivalent syntax/import sanity check
run from `qtile/`) succeeds without `ImportError`.
