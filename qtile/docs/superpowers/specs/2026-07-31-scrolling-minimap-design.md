# Scrolling Layout Minimap — Design

## Purpose

The Scrolling layout (`qtile/scrolling.py`) is a niri-inspired multi-row,
horizontally-scrollable tiling layout. Because rows can scroll
independently and windows can be spread across many rows/columns, it's
easy to lose track of "where am I" while navigating. This adds a
heads-up popup that shows the whole layout at a glance: every row,
every column in each row (sized to its actual width), which column is
focused, and which slice of the active row is currently visible on
screen.

## Scope

Read-only visualization only — no click-to-jump or drag-to-resize.
Scoped to the Scrolling layout; the popup is a no-op while any other
layout is active. Live-updating while open (not a one-shot snapshot),
matching how the existing calendar/layout-help popups already fit this
config's popup conventions but going further by staying open across
multiple actions.

## Trigger & Lifecycle

- New module `qtile/minimap_popup.py`, following the same
  factory-toggle pattern as `layout_help.py`/`calendar_popup.py`:
  `make_show_minimap()` returns a `@lazy.function`-decorated toggle
  callback.
- Keybinding: `mod+grave`, appended in `config.py` the same way
  `mod+slash` (layout help) is appended after the main `keys` list.
- On toggle: if a popup is already open, kill it (and clear the change
  listener — see below). Otherwise, check `qtile.current_layout` — if
  it isn't a `Scrolling` instance, no-op silently (matching how e.g.
  `mod+0`/`reset_width` already silently no-ops on layouts that don't
  define it). If it is, build and show the popup.
- While open, subscribe to `hook.subscribe.layout_change`. If it fires
  with a layout other than the `Scrolling` instance the popup was built
  from, kill the popup and unsubscribe — the popup would otherwise show
  stale data for a layout you've navigated away from.
- Known accepted limitation: the popup is bound to whichever
  `Scrolling` instance was current when it was opened. Switching groups
  or screens while it's open is not specifically handled and can leave
  it showing stale data for the group/screen you opened it from — same
  class of accepted rough edge as the focus-model quirk already
  documented in `Scrolling._land_on_active_row`.
- Known accepted limitation: `Scrolling.focus()` — qtile's callback for
  ANY focus change, including mouse clicks and focus-follows-mouse, not
  just keyboard navigation — does not call `_notify_change()`, so a
  mouse-driven focus change leaves the minimap showing a stale
  highlight until the next keyboard-navigation command redraws it.
  Wiring `focus()` in is deferred: it's called on every layout instance
  in a group, not just the one with an open minimap, so a naive fix
  risks over-notifying.

## Live Updates

Not every state-mutating command ends with `self.group.layout_all()` —
`next`/`previous`/`left`/`right`/`focus_first`/`focus_last` and
`move_up`/`move_down` (via `_move_to_row`) instead call
`self.group.focus(...)`, relying on qtile's own focus machinery to
trigger the relayout as a side effect. Wrapping only the
`layout_all()` call sites would silently miss updates on plain
navigation — the most common reason to have the minimap open. So
instead of consolidating `layout_all()` calls specifically, every
state-mutating `@expose_command()` method (all ~19 of them, plus
`add_client`/`remove`) gets one explicit `self._notify_change()` call
added at its end, regardless of whether that method happens to call
`layout_all()`, `group.focus()`, or neither.

`Scrolling` gains two small public methods so the popup module can hook
in without reaching into a private attribute directly:

- `set_change_listener(callback: Callable[[], None]) -> None`
- `clear_change_listener() -> None`

Internally these set/clear a single `self._change_listener` slot (not a
list — only one minimap popup is ever open at a time, so a list would
be unused generality). The popup module calls `set_change_listener`
when it opens and `clear_change_listener` when it closes (both on
manual toggle-close and on the layout-change auto-close).

## Redraw Mechanism

`qtile_extras` popups can't reflow their content after `.show()` — the
same constraint hit while adding month-paging to the calendar popup.
Since the minimap's row/column count changes shape on almost every
update, each change rebuilds and shows a fresh popup sized to the
current state, reusing the "build new, show it, kill the old one"
pattern already proven in `calendar_popup.py`'s `on_navigate` handling
(new popup shown before the old one is killed, so there's no visible
gap).

**Accepted tradeoff:** rebuilding on every keystroke means holding down
a navigation key (e.g. auto-repeating `right`) will rebuild the X
window on every repeat, which can cause visible flicker. This is
accepted for v1 rather than building debounce/throttle logic up front;
worth revisiting only if it's actually bad in practice.

## Visual Design

Approved direction: proportional bars with a viewport bracket (option
A from the visual brainstorm — see the mockup discussion in this
spec's originating conversation; not reproduced as a static file).

- Popup sized dynamically to its content, the same
  `_fit_popup_to_content`-style measurement approach used in
  `calendar_popup.py` (build → measure real Pango layout dimensions →
  resize/reposition → done), positioned top-right like the other
  popups in this config.
- One horizontal track per row (including the trailing empty row — see
  below), stacked vertically with consistent margin/gap, matching the
  `margin=6, gap=4`-style spacing convention established for the
  layout icon set.
- Each row's track is split into segments proportional to each
  column's `width_fraction` — a column that's visually wider on the
  real screen is drawn wider in the minimap too.
- Color mapping (matching the icon set's established 2-color +
  annotation convention): the focused column's segment is
  `theme['foreground']`; every other column's segment is
  `theme['disabled']`; the viewport bracket is `theme['urgent']`.
- The trailing empty row (see `Scrolling._ensure_trailing_empty_row`)
  renders as a thin, low-opacity/dashed track with no segments — a
  visual hint that scrolling down creates a new row there.
- The viewport bracket is drawn only on the active row, over whichever
  segments are currently visible on the real screen (derived from that
  row's `x_offset`
  and the real screen width) — inactive rows always display their
  `active_index` column's segment in `foreground`-vs-`disabled` terms
  but never get a bracket, since only the active row's scroll position
  is currently visible/relevant on the real screen.

## Testing

Split responsibilities the same way `calendar_popup.py` splits
`format_calendar_grid` (pure logic) from `_build_popup` (popup
construction), so the geometry math is unit-testable without a live X
connection:

- A pure function, e.g. `build_minimap_geometry(layout: Scrolling) ->
  list[RowGeometry]`, where `RowGeometry` is a small dataclass:
  `segments: list[tuple[float, bool]]` (each column's width_fraction
  paired with whether it's the focused column), `is_active_row: bool`,
  and `viewport: tuple[float, float] | None` (the visible span, as
  `(start_fraction, end_fraction)` of the row's total column width —
  `None` for every row except the active one, and `None` on the active
  row too if it has no columns, e.g. it's the trailing empty row).
  `viewport`'s fractions are computed from that row's `x_offset`, the
  sum of its columns' pixel widths, and the screen width the layout
  was last `configure()`d with (`layout._screen_rect.width`). Tested
  directly against constructed `Scrolling` instances with fake
  windows, the same way `test_scrolling.py` already tests layout
  state.
- `_build_popup` and the rebuild-on-change wiring in
  `minimap_popup.py` follow the existing `qtile=None`-safe pattern:
  tests construct with `qtile=None` and assert on control
  structure/geometry, real X interaction stays manual-verify-only via
  Xephyr.
- `Scrolling.set_change_listener`/`clear_change_listener` and the
  `_notify_change()` call sites get direct unit tests in
  `test_scrolling.py`: registering a listener and calling any
  state-mutating command invokes it exactly once; clearing it stops
  further invocations.
