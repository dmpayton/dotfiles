# Layout Keybind Help Popup — Design

## Purpose

A keybinding, `mod+slash`, that opens a small popup listing the qtile
keybindings relevant to whichever layout is currently active on the focused
screen — e.g. pressing it while `ScrollingRows` is active shows `mod+h` →
`left`, `mod+j` → `down`, etc.; switching to `Tile` and pressing it again
shows Tile's bindings instead. Built with `qtile_extras`' popup toolkit
(`qtile_extras.popup.toolkit`).

## Why introspection instead of a hand-maintained mapping

qtile has no built-in concept of "this key belongs to this layout" — the
`keys` list in `config.py` is just `Key()` objects wrapping
`lazy.layout.X()` calls, documented for humans via inline comments. A
hand-written `{layout_name: [(key, description), ...]}` table would be a
second source of truth that silently drifts out of sync with the real
`keys` list. Instead, this feature derives the mapping live:

- Each `Key`'s `.commands` tuple holds `LazyCall` objects. A call built via
  `lazy.layout.X()` has `._call.name == "X"` and
  `._call.selectors == [('layout', None)]` (confirmed by inspection —
  `('layout', None)` means "the current layout", as opposed to
  `('window', None)`, `('screen', None)`, etc. for other `lazy.*` targets).
  Scanning `keys` for calls matching that selector shape yields every
  `(human_key_combo, command_name)` pair that targets "the layout",
  regardless of which layout ends up being active.
- A layout instance's `.commands()` method (standard on every qtile
  `Layout` subclass, inherited from `CommandObject`) returns the list of
  command names it actually implements. Filtering the scanned pairs by
  `command_name in active_layout.commands()` at popup-open time produces
  exactly the bindings meaningful for whatever layout is active right now.

This means adding a new layout-targeted `Key()` to `config.py`, or adding a
new `@expose_command()` method to `scrolling.py` (or any layout), requires
no changes to this feature — the popup picks it up automatically on next
open.

## Architecture

New module `qtile/layout_help.py`, following the existing
`scrolling.py`/`sticky.py` pattern (a standalone module imported into
`config.py`). It exposes one factory function:

```python
def make_show_layout_help(keys: list[Key]) -> LazyCall:
    ...
```

`config.py` calls this once, near the bottom of the file, **after** the
per-group hotkeys loop has finished appending to `keys` (so the scan sees
the fully-finalized list), and appends the result as a new `Key`:

```python
keys.append(Key([mod], 'slash', make_show_layout_help(keys)))
```

Passing `keys` in as a parameter (rather than having `layout_help.py`
import it from `config`) avoids a circular import and keeps the module
self-contained and testable.

### Data flow

1. **Scan (cached, computed once per process/reload):** iterate `keys`;
   for each `Key`, iterate its `.commands` tuple; for each `LazyCall` whose
   `._call.selectors == [('layout', None)]`, record
   `(format_key_combo(key.modifiers, key.key), call._call.name)`. Cache
   the resulting list at module scope inside a closure created by
   `make_show_layout_help`. Since `config.py` re-executes in full on every
   qtile restart or `lazy.reload_config()`, this cache is naturally rebuilt
   fresh each time — no explicit invalidation needed, no on-disk cache
   file.
2. **Filter (per popup-open):** on each invocation, get
   `qtile.current_screen.group.layout`, call `.commands()` on it, and
   filter the cached pairs down to those whose command name is in that
   set.
3. **Format:** `format_key_combo(modifiers, key)` joins
   `[*modifiers, key]` with `+`, substituting the literal value of the
   `mod` variable (`"mod4"`) with the display string `"mod"`.

### Popup construction & styling

Built fresh on every open, via `qtile_extras.popup.toolkit.PopupGridLayout`
(row count is dynamic — depends on how many bindings the active layout
has):

- Row 0: title — the active layout's class name (`type(layout).__name__`,
  e.g. `ScrollingRows`), centered, slightly larger font.
- Rows 1..N: one `PopupText` per `(key_combo, command_name)` pair,
  left-aligned, monospace-leaning font, formatted as
  `f"{key_combo:<20}{command_name}"`.
- If N is 0 (active layout has no layout-targeted keys at all): still show
  the title row plus a single row reading "No layout-specific bindings."
  — avoids constructing a zero-row grid.
- Colors pulled from the existing `theme` dict already imported via
  `variables.py`'s `from variables import *` (used throughout
  `config.py`): `foreground` for text, `background` for the popup
  background, `accent` for the border. No new colors introduced.
- Shown via `.show(centered=True)` on `qtile.current_screen`.

### Trigger & dismiss

- Trigger: `mod+slash`.
- Dismiss: `PopupGridLayout`'s default `keymap` already includes
  `"close": ["Escape"]`, and `close_on_click=True` is the default — both
  free. Additionally, a module-level reference to the currently-open popup
  (inside the `make_show_layout_help` closure) supports toggle-close:
  pressing `mod+slash` again while a popup is already open calls `.kill()`
  on it and clears the reference, instead of opening a second popup on top
  of the first.

## Error handling & edge cases

- No windows / no current screen focus: `qtile.current_screen` is always
  valid once qtile is running (there's always a current screen), so this
  isn't a real edge case — no special handling needed.
- Active layout with zero layout-targeted keys: handled above (single
  fallback text row).
- Popup already open when `mod+slash` is pressed again: toggle-closes
  (above), rather than stacking popups.

## Testing

- **Unit-testable (no X connection needed):** the scan-and-filter logic
  (`Key` → `(key_combo, command_name)` extraction, and filtering by a
  layout's `.commands()`) operates on real `libqtile.config.Key` and
  `libqtile.lazy.LazyCall` objects, which can be constructed directly in a
  test without a running qtile core. `format_key_combo` is a pure string
  function. These get unit tests in `qtile/test_layout_help.py`, following
  the same `.venv`/pytest setup used for `test_scrolling.py`.
- **Manual-verify only:** actually rendering a `Popup` requires a live
  qtile core (`_configure(qtile)` needs a real drawer/window), so the
  popup's visual appearance and dismiss behavior are verified manually via
  a nested Xephyr session, the same approach used for Task 7 of the
  ScrollingRows work.
