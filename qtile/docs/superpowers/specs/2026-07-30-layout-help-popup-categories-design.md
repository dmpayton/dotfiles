# Layout Help Popup — Categorized Bindings

## Purpose

Extend the `mod+slash` layout keybind help popup (built in
`2026-07-30-layout-keybind-help-popup-design.md`) to group the bindings it
displays into categories instead of one flat list, so a layout with a dozen
commands reads as a few labeled clusters rather than an undifferentiated
wall of text.

## Category source

Commands have no introspectable "category" (unlike the layout-targeting,
which is detected from the command-graph selector). A small, hand-maintained
`command_name -> category` dict in `layout_help.py` covers this — flat and
shared across all layouts (much smaller than a per-layout table, since
command names repeat across layouts, same reasoning as the original design's
rejection of a per-layout description table).

Current mapping, covering all 24 command names presently reachable across
this config's layouts:

- **Focus**: `left`, `right`, `up`, `down`, `next`, `previous`
- **Move / Reorder**: `shuffle_left`, `shuffle_right`, `shuffle_up`,
  `shuffle_down`, `move_up`, `move_down`
- **Resize**: `grow_width`, `shrink_width`, `reset_width`, `grow`, `shrink`,
  `increase_ratio`, `decrease_ratio`, `increase_nmaster`, `decrease_nmaster`,
  `maximize`, `normalize`
- **Structure**: `add`, `delete`

Any command not in the dict falls into an **Other** category — nothing
silently disappears if a new layout/command is added later without updating
the mapping.

## Rendering

`CATEGORY_ORDER = ['Focus', 'Move / Reorder', 'Resize', 'Structure',
'Other']` is the fixed display order. `_build_popup` groups the
already-filtered `bindings` list by category (preserving each binding's
original scan order within its category — the order it appears in `keys`,
not alphabetical) and renders: title row, then for each **non-empty**
category (only categories with at least one binding for the active layout
are shown) a slim, accent-colored header row (category name, e.g. `FOCUS`)
followed by its binding rows. Row count becomes dynamic based on how many
categories and bindings are present, replacing the prior flat enumeration.

The existing "No layout-specific bindings." fallback (for a layout with
zero bindings) is unaffected — it's a whole-layout fallback, not per-category.

## Testing

Extends the existing `_build_popup` unit tests (added in the original
popup's final-review fix wave) with cases asserting: bindings from
different categories produce separate header rows in `CATEGORY_ORDER`;
a category with no bindings for the active layout produces no header row;
row count matches `1 (title) + sum over included categories of
(1 header + len(bindings in that category))`.
