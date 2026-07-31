# Calendar Popup — Design

## Purpose

Replace the clock widget's click-to-show-calendar behavior — currently
`os.system('notify-cal.py')`, which shells out to `bin/notify-cal.py` to
build a colorized `cal` output and send it as a desktop notification via
`notify-send` — with a `qtile_extras` popup, consistent with the
`mod+slash` layout keybind help popup already built in this config.
`bin/notify-cal.py` itself is left untouched and unused; nothing deletes it.

## Scope

Matches the existing script's behavior exactly: renders the current
month's `cal` output, colorized (weekend days, today, header, month
title), no month navigation. No new interaction surface beyond what
`notify-cal.py` already provides visually.

## Architecture

New module `qtile/calendar_popup.py`, following the `layout_help.py`
pattern:

- `format_calendar_body(today: int | None = None, cal_output: str | None = None) -> str`
  — applies the same Pango-markup coloring logic as `bin/notify-cal.py`
  (weekend/weekday/today/header coloring, monospace font span), but reads
  colors from the real `theme` dict (`from variables import theme`)
  instead of a separate hardcoded copy of the palette. `today` defaults to
  `datetime.date.today().day` and `cal_output` defaults to running `cal`
  via `subprocess` when not supplied — both parameters exist so tests can
  inject fixed values instead of depending on the real date/`cal` binary.
  Returns the combined title + body markup string, ready to hand to a
  `PopupText` with `markup=True`.
- `_build_popup(qtile) -> PopupGridLayout` — a single-cell
  `PopupGridLayout` (`rows=1, cols=1`) containing one `PopupText`
  (`markup=True`, monospace-leaning font, `can_focus=True` +
  `highlight=theme['background']` for the same reason the layout-help
  popup's title control needs it — `PopupGridLayout` only wires up
  Escape/keyboard handling with at least one focusable control), styled
  with `background=theme['background']`, `border=theme['accent']`.
- `make_show_calendar()` — factory returning a `@lazy.function`-decorated
  callback, following the exact toggle-close pattern from
  `make_show_layout_help`: a closure-scoped `state['popup']` reference;
  re-invoking while a popup is still open (`not popup._killed`) closes it
  instead of opening a second one.

## Trigger & position

- Trigger: `config.py`'s `Widget.clock` dict's
  `mouse_callbacks={'Button1': ...}` changes from
  `lambda: os.system('notify-cal.py')` to `make_show_calendar()()` — same
  `@lazy.function` mechanism already used for `mod+slash`, which
  `libqtile`'s widget `mouse_callbacks` accepts directly (confirmed:
  "Accepts functions and `lazy` calls").
- Position: `popup.show(relative_to=3, relative_to_bar=True)` — anchors
  near the top-right of the screen, just below the bar (`relative_to_bar`
  adjusts for bar height), close to where the clock sits at the right end
  of the bar's widget list. Not pixel-exact to the click location (qtile
  doesn't expose that through `mouse_callbacks`), but visually connected
  to the clock rather than centered on screen.

## Dismiss

Same three paths as the layout-help popup: `Escape`
(`PopupGridLayout`'s default `keymap`), click-outside (default
`close_on_click=True`), and clicking the clock again while the popup is
open (toggle-close via the closure's `state['popup']` check).

## Testing

`format_calendar_body`'s coloring logic (the line-by-line cell coloring,
today-highlighting, weekend/weekday distinction) is pure string
manipulation over `cal`'s output and gets unit tests in
`qtile/test_calendar_popup.py`, following the same approach as
`test_layout_help.py` — using the `today`/`cal_output` parameters
described above so tests aren't date-dependent (unlike
`bin/notify-cal.py`, which hardcodes `datetime.date.today()` at import
time). `_build_popup` is unit-testable the same way it was for
`layout_help.py` (`qtile=None`, no live X connection needed — only
`.show()`/`._configure()` touch real X). The trigger/position/dismiss
behavior is manual-verify-only via Xephyr, same caveat as before.
