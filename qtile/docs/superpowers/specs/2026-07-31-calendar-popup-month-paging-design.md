# Calendar Popup Month Paging — Design

## Purpose

Add prev/next navigation to the calendar popup (`qtile/calendar_popup.py`)
so it can page between months and years instead of always showing the
current month. The popup already parameterizes its rendering by
`month`/`year` as a seam for exactly this.

## Scope

- Page one month at a time, and one year at a time, in either direction.
- Both a clickable UI (arrow controls flanking the month title) and
  keybindings while the popup has focus.
- Always opens on the current month; paging state is not remembered
  between opens.
- Unbounded paging range in both directions — `cal` handles arbitrary
  month/year, no artificial limit.
- Does not touch the existing temporary dismiss behavior (Escape and
  click-outside/focus-change disabled, closes only via clock re-click) —
  orthogonal, left as-is.

## Architecture

### Splitting `format_calendar_body`

The current single function that returns "title + blank line + grid" is
split into two, so the title and grid can be redrawn independently as
separate popup controls:

- `format_month_title(month: int, year: int) -> str` — returns just the
  colored/bolded title span (e.g. `<span foreground="..."><big><b>July
  2026</b></big></span>`), extracted from `cal`'s own header line via
  `subprocess.check_output(['cal', str(month), str(year)])`.
- `format_calendar_grid(month: int | None = None, year: int | None =
  None, today: datetime.date | None = None, cal_output: str | None =
  None) -> str` — the existing day-grid coloring logic (weekend/weekday/
  today/header coloring, monospace span), with the same defaulting and
  `cal_output` injection behavior `format_calendar_body` has today. This
  is a rename/narrowing of the existing function: it no longer includes
  the title line.

`format_calendar_body` is removed — its only caller was `_build_popup`,
which now calls the two new functions directly.

### Popup layout

`_build_popup` becomes a `PopupGridLayout` with more structure:

- Row 0: four arrow controls flanking the title —
  `«` (prev year) `‹` (prev month) **title** `›` (next month) `»` (next
  year). Title is a `PopupText` named `'title'` (so it can be targeted
  by `update_controls`); arrows are `PopupText` controls whose `Button1`
  mouse_callback triggers paging (qtile_extras auto-sets `can_focus` on
  a control once it has a `Button1` callback, so no separate `can_focus`
  flag is needed for them). All controls — arrows, title, and the grid —
  get `highlight=theme['background']` so keyboard Tab-focus never shows
  a visible highlight box, matching the existing title/grid treatment.
- Row 1: the day grid, a `PopupText` named `'body'`, spanning the full
  width of row 0's columns.

### Paging state and redraw

`_build_popup` holds mutable paging state in a closure-local dict:
`{'month': ..., 'year': ..., 'today': ...}`, seeded from
`datetime.date.today()` once, at build time. `today` is fixed for the
life of the popup — paging (or leaving the popup open past midnight)
never changes which day is considered "today" for highlighting purposes
during that session; reopening the popup re-seeds it.

A `_page(delta_months=0, delta_years=0)` closure:

1. Computes the new `(month, year)` from the current state plus the
   deltas (handling month rollover via `divmod` on a zero-based total
   month count).
2. Updates the state dict.
3. Calls `popup.update_controls(title=format_month_title(month, year),
   body=format_calendar_grid(month, year, today=state['today']))` —
   `qtile_extras`'s built-in mechanism for redrawing named controls
   in place, without rebuilding the popup.

The four arrow controls' `Button1` callbacks call `_page` with the
appropriate single delta (`delta_months=-1`, `delta_months=1`,
`delta_years=-1`, `delta_years=1`).

### Keybindings

While the popup has focus, in addition to the existing arrow-key/Tab
control navigation:

- `comma` / `period` step one month back/forward.
- `less` / `greater` (i.e. shift+comma / shift+period — the `<`/`>`
  characters) step one year back/forward.

`qtile_extras` popups own their key handling directly — `_configure()`
assigns `popup.win.process_key_press` to the popup's own handler, and
(unlike normal qtile `Key()` bindings) there's no global X grab
involved, so these keys are only ever intercepted while this specific
popup window has input focus; they never affect typing in any other
window. Implementation-wise, after `popup.show(...)`, wrap the existing
`process_key_press` handler: check the four new keysyms (looked up via
`libqtile.backend.x11.xkeysyms.keysyms`, the same table `qtile_extras`
itself uses) and call `_page` accordingly; otherwise fall through to the
original handler so Tab/Escape/select navigation keeps working
unchanged.

## Testing

`format_month_title` and `format_calendar_grid` get unit tests
following the same pattern as the current `format_calendar_body` tests
in `qtile/test_calendar_popup.py` (using the `month`/`year`/`today`/
`cal_output` parameters so tests don't depend on the real `cal` binary
or the real current date), split across the two functions instead of
one. `_page`'s month/year rollover arithmetic gets direct unit tests
(e.g. December + 1 month → January of the next year; January − 1 month →
December of the previous year; a year step keeping the month fixed).
`_build_popup`'s structure (row/col counts, control names, presence of
mouse_callbacks on the arrow controls) is unit-testable the same way
existing `_build_popup` tests are (`qtile=None`, no live X connection
needed). The key-press wrapping and actual click/keyboard interaction
remain manual-verify-only via Xephyr, same caveat as every other popup
feature in this config.
