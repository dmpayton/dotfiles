# Popup Configurable Classes — Design

## Purpose

The three popups in `qconfig/popups/` (`calendar.py`, `scrolling_minimap.py`,
`layout_help.py`) are each a `make_show_X()` factory function closing over
module-level constants (margins, colors, fonts, offsets) and a private
`state: dict` for toggle/lifecycle bookkeeping. None of this is
configurable from a consumer's `config.py` — every value is hardcoded in
the module.

This is the first step toward eventually extracting these (and other
modules built this session) into a standalone third-party qtile-utils
package, or PR-ing some into qtile-extras. That means visual/behavioral
knobs need to become constructor parameters instead of module constants,
and the modules need to stop assuming anything about *this specific repo*
(its theme module, its config module's name).

## Architecture

Each popup becomes a class subclassing `libqtile.configurable.Configurable`
directly (there's no shared qtile base class for popups the way `Layout`
serves `Scrolling`) — the same `defaults` list + `add_defaults()` +
`self.X` attribute-resolution mechanism already used by
`qconfig/scrolling.py`'s `Scrolling(Layout)`. Only genuinely user-facing
knobs (spacing, colors, fonts, labels) become `defaults` entries; internal
implementation details (values only meaningful for the qtile-less unit
test path, or derived/structural constants) stay as module-level constants
or hardcoded literals inside the class.

The current closure-based `state: dict` (open popup reference, change
listeners, cached scan results) becomes plain instance attributes
(`self._popup`, `self._change_listener`, etc.), initialized in `__init__`.

Each class is instantiated once in `config.py`, with your actual theme
colors passed in explicitly as constructor kwargs — the popup modules
themselves stop importing `qconfig.variables` entirely, so they carry no
dependency on this repo's specific theme.

## `CalendarPopup` (`qconfig/popups/calendar.py`)

**Configurable defaults** (generic fallback values, not tied to any theme):
- `margin` (default `15`) — outer popup padding
- `x_offset` (default `-9`), `y_offset` (default `47`) — popup position relative to the bar
- `title_bar_padding` (default `6`) — gap between the title container's edge and its buttons/text
- `title_bar_radius` (default `8`) — corner rounding of the title container
- `fontsize` (default `18`)
- `mono_font` (default `'monospace'`) — day-grid font family
- `month_color`, `today_color`, `weekend_color`, `weekday_color` (generic hex fallbacks, e.g. `'#ffffff'`)
- `prev_year_label` (default `'«'`), `prev_month_label` (default `'‹'`), `next_month_label` (default `'›'`), `next_year_label` (default `'»'`)

**Internal only** (module-level constants, not exposed): `popup_width`,
`row_height` (initial-guess seed values immediately overridden by
`_fit_popup_to_content` once a real qtile connection exists — only matter
for the `qtile=None` unit-test path), `title_row_span` (always `1`,
structural), `title_body_gap` (derived spacing, not exposed per user
decision).

`ARROW_HOVER_BACKGROUND` (currently derived via `_lighten(theme['background'])`)
becomes derived from `self.background` instead — computed once in
`__init__` after `add_defaults`, not a module constant.

## `ScrollingMinimapPopup` (`qconfig/popups/scrolling_minimap.py`)

**Configurable defaults:**
- `screen_height` (default `60`) — the one fixed anchor everything else scales from
- `margin` (default `15`), `gap` (default `4`)
- `x_offset` (default `-9`), `y_offset` (default `47`)
- `window_inset` (default `4`) — vertical inset for column rectangles
- `focused_color` — the layout's truly active column (generic hex fallback)
- `row_focus_color` — another row's own remembered focus (generic hex fallback)
- `unfocused_color` — everything else (generic hex fallback)
- `viewport_color` — no baked-in alpha/opacity; if the caller wants
  transparency they bake it into the hex string they pass in (e.g.
  `theme['urgent'] + 'af'`) — this module has no opinion on opacity
- `background`, `border` — popup background/border colors

**Internal only:** the real-screen aspect-ratio fallback. `_content_width`
gains a `qtile` parameter (threaded through from `_build_popup`, which
already receives it); when `layout._screen_rect` is `None` (layout never
configured against a real screen yet) it now computes the aspect ratio
from `qtile.current_screen.width`/`.height` if `qtile` is not `None`,
falling back to a hardcoded `16/9` constant only in the `qtile=None`
unit-test path. `DEFAULT_ASPECT_RATIO` is therefore no longer a
configurable default — it's purely a last-resort literal for tests with
no live qtile instance at all.

## `LayoutHelpPopup` (`qconfig/popups/layout_help.py`)

**Configurable defaults:**
- `row_height` (default `26`), `margin` (default `10`), `popup_width` (default `420`)
- `foreground`, `background`, `accent` (generic hex fallbacks)

**Not configurable:** `COMMAND_CATEGORIES`/`CATEGORY_ORDER` stay hardcoded
module-level data — they're specific to this repo's custom `Scrolling`
layout's command set, and the user explicitly chose not to generalize
this yet (revisit only if/when this popup is actually used against a
different layout).

**Keybinding source:** the callback (`show_layout_help`, called with the
live `qtile` instance) reads `qtile.config.keys` directly — libqtile's own
`Qtile` core manager stores the loaded config as `self.config`
(`libqtile/core/manager.py`; qtile itself reads `self.config.keys`
internally at several call sites), so this needs neither a constructor
argument nor the `import config` this session added a few turns before
this spec — both would tie the popup to assumptions about the consuming
repo (an argument type/shape, or a module literally named `config`) that
`qtile.config.keys` sidesteps entirely, since it's a stable attribute of
the running qtile instance regardless of what any consumer names their
config file.

## `config.py` Changes

Each popup is instantiated once, passing your actual theme colors
explicitly:

```python
calendar_popup = CalendarPopup(
    month_color=theme['urgent'], today_color=theme['urgent'],
    weekend_color=theme['accent'], weekday_color=theme['foreground'],
)
scrolling_minimap_popup = ScrollingMinimapPopup(
    focused_color=theme['foreground'], row_focus_color=theme['accent'],
    unfocused_color=theme['disabled'], viewport_color=theme['urgent'] + 'af',
    background=theme['background'], border=theme['accent'],
)
layout_help_popup = LayoutHelpPopup(
    foreground=theme['foreground'], background=theme['background'],
    accent=theme['accent'],
)
```

The bound show-methods replace the current `make_show_X()()` call sites,
e.g. `Key([mod], 'slash', layout_help_popup.show())`,
`Key([mod], 'grave', scrolling_minimap_popup.show())`, and the existing
clock-widget click callback (`mouse_callbacks={'Button1': ...}`) points at
`calendar_popup.show()`.

## Testing

Every existing test's *behavior* stays the same — this is a structural
conversion (closures/module functions → class + instance attributes +
constructor kwargs), not a logic change. Tests move from calling bare
module functions/constants to constructing an instance first (e.g.
`CalendarPopup()._build_popup(None)` instead of
`calendar_popup._build_popup(None)`, or however the class ends up
organizing its private build methods) and asserting against
`instance.margin` etc. instead of module-level constants. Tests that
exercise non-default values construct the class with explicit kwargs
(e.g. `CalendarPopup(margin=30)`) instead of monkeypatching a module
constant.
