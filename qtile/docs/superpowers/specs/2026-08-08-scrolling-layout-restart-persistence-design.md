# Scrolling Layout Restart Persistence — Design

## Purpose

`Scrolling` (`qconfig/scrolling.py`) organizes windows into per-group rows,
each row an ordered list of columns with their own width fractions — used
to keep one row per project (sjvair, root access, qtile, etc.). qtile's
`mod+ctrl+r` restart (`os.execv`-based; the WM process re-execs in place,
so the X server and every terminal window survive untouched) preserves
which group is on which screen and which layout type each group uses
(qtile's own `QtileState`), but nothing about a layout's own internal
structure. On restart, `Scrolling` re-discovers each surviving window and
re-inserts it via the normal `add_client()` path in whatever order qtile
happens to re-manage them — destroying the row/column arrangement, its
per-column widths, and which window/row was focused.

This only targets in-session restarts (`mod+ctrl+r`, or a crash followed
by a restart of the same X session) — not surviving a full logout/reboot,
since a crash serious enough to end the X session also kills the terminal
processes themselves, at which point there's nothing left to re-arrange.

## Mechanism

A new module, `qconfig/helpers/scrolling_state.py`, follows the same
save-to-JSON / load-at-startup pattern `qconfig/helpers/screen_locks.py`
already established for persisting screen locks across restarts.

### Saving

```python
def save_scrolling_state(*_args) -> None: ...
```

Subscribed to `hook.subscribe.restart` in `config.py`. This hook fires at
the very top of qtile's `restart()` command — before any teardown — so
every group, layout, and window is still fully alive and queryable.

For every group in `qtile.groups`, find that group's `Scrolling` instance
(scan `group.layouts` for `isinstance(layout, Scrolling)`; skip groups
with no `Scrolling` layout configured — e.g. `ScratchPad`). Serialize:

- for each row except the trailing empty one: each column's
  `window.wid` (the raw X11 window ID, stable across a `mod+ctrl+r`
  restart since the underlying X window is never destroyed) and
  `width_fraction`, in order; and the row's `active_index`
- the layout's `active_row_index`

Write one JSON file, keyed by group name, to
`~/.cache/qtile/scrolling_state.json` (same directory `screen_locks.py`
uses):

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

Every save fully overwrites the file with the current state of every
group that exists *right now* — there is no incremental merge. A group
removed from `config.py`'s `groups` list simply won't be present in
`qtile.groups` at the next save, so it silently drops out of the file
with no explicit cleanup step required.

### Loading

```python
def load_and_apply_scrolling_state(*_args) -> None: ...
```

Subscribed to `hook.subscribe.startup` in `config.py`, alongside the
existing `_load_screen_locks` startup hook (same hook, same ordering
convention).

Read the JSON file; a missing or corrupt file is a silent no-op (same
handling as `load_screen_locks`). For each saved group name still present
in `qtile.groups_map`:

1. Find that group's `Scrolling` instance the same way `save` does.
2. Rebuild `layout.rows` directly (not via `add_client`, which assumes
   interactive insert-at-active-index semantics tied to focus) — for each
   saved row, construct fresh `Column(window, width_fraction)` objects for
   every saved `wid` still present in `qtile.windows_map` (a window closed
   between the save and the restart landing is silently skipped), append
   them into a new `Row()`, and set that row's `active_index` from the
   saved value, clamped into range in case a skipped window shifted it.
3. Append the trailing empty `Row()` `Scrolling` always keeps.
4. Set `layout.active_row_index` from the saved value, clamped into range.
5. If the previously-active window survived, `group.focus(window,
   warp=False)` to restore per-group focus without moving the mouse.
6. `group.layout_all()` to re-render.

A saved group name no longer in `qtile.groups_map` (removed from
`config.py`) is skipped entirely. A group with no saved entry (newly
added to `config.py`, or never had a `Scrolling` layout) is left
untouched — normal empty-layout behavior.

## Wiring (`config.py`)

```python
from qconfig.helpers.scrolling_state import load_and_apply_scrolling_state, save_scrolling_state
...
hook.subscribe.restart(save_scrolling_state)

@hook.subscribe.startup
def _load_scrolling_state():
    load_and_apply_scrolling_state()
```

## Testing

Unit tests for `save_scrolling_state` and `load_and_apply_scrolling_state`
in `tests/`, following the existing `FakeWindow`/`FakeGroup` conventions
from `tests/test_scrolling.py`, plus fake `qtile`/`hook` module state as
needed. Covers:

- round-trip: build a multi-row, multi-column `Scrolling` instance across
  two groups, save, construct fresh `Scrolling` instances simulating a
  restart, load, and assert rows/columns/widths/active indices/focus all
  match
- a window ID present in the saved state but no longer in
  `qtile.windows_map` (closed before restart landed) is skipped without
  error, and doesn't leave gaps in the remaining row's ordering
- a saved group name no longer in `qtile.groups_map` is skipped without
  error
- a missing or corrupt state file on load is a silent no-op

The actual `hook.subscribe.restart`/`hook.subscribe.startup` firing isn't
practically testable in-process (it requires a real qtile restart); tests
exercise `save_scrolling_state`/`load_and_apply_scrolling_state` directly.
