# ScrollingRows Layout Design

## Purpose

A custom qtile layout, `ScrollingRows`, implementing a Niri-style scrollable-tiling
model within a single qtile group: windows are arranged in horizontally
scrolling rows, and the user switches between rows vertically. Only one row is
ever fully visible at a time (an instant viewport swap on row change, not a
literal 2D scroll). Column (window) width is adjustable via preset fractions
of screen width.

## Architecture

Implemented as a standalone module, `scrolling.py`, at the repo root,
following the existing pattern of `sticky.py` and `custom_widgets.py`:
imported into `config.py`, instantiated in the `layouts` tuple, and paired
with new `Key()` bindings.

### Data model

- **Column**: wraps exactly one window (no in-column stacking). Holds a
  `width_fraction` (one of the preset values) used to compute pixel width
  from the screen rect.
- **Row**: an ordered list of Columns, plus a horizontal scroll offset
  (`x_offset`, in pixels) used when laying out columns that overflow the
  screen width.
- **Layout state**: an ordered list of Rows and an `active_row` index. The
  list always has exactly one trailing empty Row appended after the last
  non-empty Row (mirroring Niri's dynamic workspaces — always one spare at
  the end). Any other Row that becomes empty (its last Column removed) is
  deleted immediately, and `active_row` is adjusted to remain valid.

Only the active row's windows are shown (`.unhide()` + `.place()`); all
others are `.hide()`d. This keeps `configure()` cheap and avoids needing to
reason about occluded/off-screen row geometry.

## Behaviors

- **Horizontal scroll (within a row):** `left()` / `right()` move focus to
  the previous/next Column in the active row. On layout, `x_offset` is
  recomputed to be the minimum shift needed to keep the focused Column fully
  on screen (shift left if its left edge is off-screen, shift right if its
  right edge is off-screen) — the viewport follows focus, as in Niri.
- **Vertical scroll (rows):** `up()` / `down()` change `active_row` by one
  and trigger a re-layout; this is an instant swap of which row's windows
  are visible, not partial/simultaneous visibility of multiple rows. No
  wraparound at the top/bottom edges (calls at the boundary are no-ops).
  Scrolling down past the last real row lands on the trailing empty row.
- **New window placement:** a newly managed window becomes a new Column,
  inserted immediately after the currently focused Column in the active row,
  at the default width fraction (`0.5`). Focus moves to the new window. If
  the active row was empty (i.e. it was the trailing spare row), a new
  trailing empty row is appended after it.
- **Width cycling:** preset fractions are `[1/3, 1/2, 2/3, 1.0]`.
  `grow_width()` / `shrink_width()` move the focused Column to the next
  larger/smaller preset, clamped at the ends (no wraparound).
  `reset_width()` resets the focused Column to the default fraction (`0.5`).
- **Move window across rows:** `move_up()` / `move_down()` remove the
  focused Column from its Row and insert it into the adjacent Row (creating
  a new trailing empty Row if it moved into what was previously the last
  one), preserving its `width_fraction`. The source Row is pruned if it
  becomes empty, per the rule above. `active_row` follows the moved window.
- **Shuffle within row:** `shuffle_left()` / `shuffle_right()` swap the
  focused Column with its horizontal neighbor (reordering only — no scroll
  or focus-target change beyond following the moved Column).

## Commands

Exposed via `@expose_command()` on `ScrollingRows`, callable as
`lazy.layout.<name>()`:

| Command | Behavior |
|---|---|
| `left()` / `right()` | Focus previous/next column in row, scroll viewport to follow |
| `up()` / `down()` | Switch active row up/down |
| `shuffle_left()` / `shuffle_right()` | Swap focused column with horizontal neighbor |
| `move_up()` / `move_down()` | Move focused window to row above/below |
| `grow_width()` / `shrink_width()` | Cycle focused column to next larger/smaller width preset |
| `reset_width()` | Reset focused column to default width fraction |

Standard `Layout` API methods (`add_client`, `remove`, `configure`,
`focus_first`, `focus_last`, `focus_next`, `focus_previous`, `next`,
`previous`) are implemented per the base class contract. `next()` /
`previous()` and `focus_next()` / `focus_previous()` cycle through Columns
in the active row only (matching existing `mod+Tab` bindings elsewhere in
this config); they do not cycle across rows.

## Keybindings

Added to the existing `keys` list in `config.py`, using the existing `mod`:

- `mod+Left` / `mod+Right` → `left()` / `right()`
- `mod+ctrl+Up` / `mod+ctrl+Down` → `up()` / `down()` (row switch)
- `mod+shift+Left` / `mod+shift+Right` → `shuffle_left()` / `shuffle_right()`
- `mod+shift+ctrl+Up` / `mod+shift+ctrl+Down` → `move_up()` / `move_down()`
- `mod+equal` / `mod+minus` (existing keys, extended with this layout's
  commands alongside the other layouts already bound there) → `grow_width()`
  / `shrink_width()`

## Error handling & edge cases

- Empty group (no windows managed at all): `configure()` is never called
  (no windows to configure); `focus_first()` / `focus_last()` return `None`.
- The single trailing empty Row is structural bookkeeping, not a
  user-visible "empty state" — `active_row` can point at it (e.g. after
  scrolling all the way down), and it silently becomes a real Row the
  moment a window lands there via `add_client`.
- `remove()` on the last window in a non-trailing Row deletes that Row and
  shifts `active_row` down by one if the deleted Row's index was less than
  `active_row`, so the same logical Row stays active; if the removed
  window's Row *was* the active Row, the next Row (now at the same index)
  becomes active, or the previous Row if none follows.

## Testing

Automated `pytest` tests in `test_scrolling.py`, mirroring the structure and
fixtures used by qtile's own layout tests (e.g.
`test/layouts/test_columns.py` in the qtile source tree checked out at
`/home/derek/dev/qtile`) — using qtile's `BareConfig`-style test harness to
drive a headless layout instance through `add_client`/`remove`/command
sequences and assert on resulting geometry and focus state. Covers: basic
horizontal scroll-follows-focus, row switching and the trailing-empty-row
invariant, width cycling clamping, move-across-rows including row creation
and pruning, and focus/remove edge cases at row boundaries.
