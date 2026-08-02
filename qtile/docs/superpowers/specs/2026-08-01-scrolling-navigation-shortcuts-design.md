# Scrolling Layout Navigation Shortcuts — Design

## Purpose

Three niri-inspired additions to the `Scrolling` layout (`qtile/scrolling.py`),
identified during a broader discussion of niri feature parity:

1. **Center-column-on-focus** — optionally center the active column in the
   screen when scrolling it into view, instead of always edge-aligning.
2. **Move to start/end** — move the active column to the first/last position
   in its row in one shortcut, instead of repeated `shuffle_left`/`shuffle_right`.
3. **Bulk resize** — resize every column in the active row together, stepping
   through `WIDTH_PRESETS` the same way `grow_width`/`shrink_width` already
   step a single column.

A fourth niri feature — multi-window stacked columns (`consume`/`expel`) — was
discussed and explicitly shelved; it's a larger redesign of the `Column`
model and is out of scope here.

## 1. Center-column-on-focus

- New `Configurable` option on `Scrolling`: `center_focused_column` (bool,
  default `False`), declared in `defaults` the same way `border_focus`/
  `border_normal` already are. Sets the layout's initial centering behavior,
  configurable from `config.py` at layout-instantiation time.
- New `@expose_command() toggle_center_focus() -> None` flips
  `self.center_focused_column` at runtime and re-applies `_scroll_into_view`
  to the active row so the effect is visible immediately. Calls
  `self._notify_change()`.
- `_scroll_into_view(row)` changes: when `self.center_focused_column` is
  `True`, compute the centered offset for the active column —
  `centered = left + width / 2 - screen_width / 2` (where `left`/`width` are
  the active column's existing pixel offset/width calculations already
  present in the method) — and use that as `row.x_offset` *before* applying
  the existing clamp step (`max(0, min(x_offset, total_width - screen_width))`,
  falling back to `0` when the row fits within one screen). This means
  centering silently degrades to an edge-aligned result whenever true
  centering isn't possible (row narrower than the screen, or active column
  near either end of a wider row) — no special-casing needed beyond reusing
  the clamp that's already there.
  When `self.center_focused_column` is `False`, behavior is unchanged from
  today (the existing edge-align logic).

## 2. Move to start/end

- New `@expose_command() move_to_start() -> None` and
  `move_to_end() -> None` on `Scrolling`.
- Each: no-ops if the active row has 1 or fewer columns, or if the active
  column is already at the target position. Otherwise, removes the active
  column from `row.columns` and reinserts it at index `0` (start) or
  `len(row.columns)` (end — after removal, so it lands last), then updates
  `row.active_index` to the column's new index so focus follows it.
- Calls `self._scroll_into_view(row)` afterward (position changed, may now
  be off-screen) and `self._notify_change()`.

## 3. Bulk resize

- New `@expose_command() bulk_grow_width() -> None` and
  `bulk_shrink_width() -> None` on `Scrolling`.
- Each computes the active column's next preset the same way
  `grow_width`/`shrink_width` already do (index into `self.width_presets`,
  clamped at the ends — no wraparound, matching existing behavior), then
  assigns that resulting fraction to **every** column in the active row
  (not just the active one), clearing each column's `pre_maximize_fraction`
  the same way `grow_width`/`shrink_width`/`reset_width` already do for the
  single column they touch (so a later un-maximize doesn't restore a stale
  pre-bulk-resize width).
- On a single-column row, behaves identically to `grow_width`/`shrink_width`.
- Calls `self._scroll_into_view(row)`, `self.group.layout_all()`, and
  `self._notify_change()` — the same three calls `grow_width`/`shrink_width`
  end with.

## Keybindings (`qtile/config.py`)

| Command | Binding |
|---|---|
| `toggle_center_focus` | `mod+c` |
| `move_to_start` | `mod+shift+bracketleft` |
| `move_to_end` | `mod+shift+bracketright` |
| `bulk_grow_width` | `mod+control+equal` |
| `bulk_shrink_width` | `mod+control+minus` |

All appended alongside the existing `lazy.layout.*` keys in `config.py`.

## Layout help integration

`layout_help.py`'s `COMMAND_CATEGORIES` gets new entries so these show up in
the `mod+slash` help popup automatically (via the existing
`scan_layout_keys`/`_group_by_category` machinery — no other changes needed
there):

- `toggle_center_focus` → `'Focus'`
- `move_to_start` → `'Move / Reorder'`
- `move_to_end` → `'Move / Reorder'`
- `bulk_grow_width` → `'Resize'`
- `bulk_shrink_width` → `'Resize'`

## Testing

All three follow the existing `test_scrolling.py` conventions
(`FakeWindow`/`FakeGroup`/`make_layout()`/`render()`):

- **Center-column-on-focus**: a row wider than the screen, with
  `center_focused_column=True`, asserts `row.x_offset` centers the active
  column rather than edge-aligning it; a matching test with the default
  `False` asserts today's edge-align behavior is unchanged. A test with a
  row narrower than the screen and centering enabled asserts `x_offset`
  still clamps to `0` (centering has no effect when the whole row already
  fits). A test for `toggle_center_focus()` asserts it flips the flag and
  triggers a rescroll.
- **Move to start/end**: tests for a multi-column row asserting the active
  column moves to index 0 / last index and `row.active_index` follows it;
  a single-column row asserts both commands no-op (column list and
  `active_index` unchanged).
- **Bulk resize**: a row with columns at mixed widths asserts
  `bulk_grow_width`/`bulk_shrink_width` step the active column's preset and
  apply that same resulting fraction to every column in the row; a test at
  the top of `WIDTH_PRESETS` asserts `bulk_grow_width` no-ops (matching
  `grow_width`'s existing clamp-at-the-end behavior), and similarly for
  `bulk_shrink_width` at the bottom.
