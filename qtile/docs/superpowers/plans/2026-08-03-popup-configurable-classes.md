# Popup Configurable Classes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert the three popup modules in `qconfig/popups/` from `make_show_X()` factory functions closing over module-level constants into classes subclassing `libqtile.configurable.Configurable`, with visual/behavioral knobs as constructor kwargs instead of hardcoded module constants.

**Architecture:** Each popup becomes a class with a `defaults` list (name, generic-fallback-value, description tuples) + `add_defaults()` — the same pattern `qconfig/scrolling.py`'s `Scrolling(Layout)` already uses. The current closure-based `state: dict` (open popup, change listeners, cached scans) becomes plain instance attributes. Each class stops importing `qconfig.variables` — colors are generic hex fallbacks in `defaults`, with `config.py` passing the repo's actual theme colors in explicitly at instantiation. Tasks proceed simplest-to-most-complex: `layout_help.py` first (smallest, no color-dependent pure functions), then `scrolling_minimap.py`, then `calendar.py` (largest — several pure functions become methods since they read configurable colors), then `config.py` wiring last.

**Tech Stack:** Python 3.14, qtile 0.36.0, qtile_extras, pytest (via `qtile/.venv/bin/pytest`).

## Global Constraints

- No behavior changes beyond what's explicitly called out below (the `qtile.config.keys` fix for `layout_help`, and the `qtile.current_screen`-based aspect-ratio fallback for `scrolling_minimap`) — every other change is structural (constants → constructor kwargs).
- Each class's `defaults` list uses **generic hex fallback colors** (not `qconfig.variables.theme`) — the popup modules stop importing `qconfig.variables` entirely.
- Each class's `show()` method returns the already-invoked `LazyCall` (matches the old `make_show_X()()` double-call collapsed into one method call) — e.g. `Key([mod], 'grave', scrolling_minimap_popup.show())`, not `.show()()`.
- `layout_help.py`'s `LayoutHelpPopup` reads keybindings via `qtile.config.keys` (passed into its scanning method at call time, since it already receives `qtile`), not `import config` and not a constructor argument — `libqtile`'s core `Qtile` manager stores the loaded config as `self.config` (`libqtile/core/manager.py:88`; qtile itself reads `self.config.keys` internally), so this needs no assumption about any particular module name.
- `COMMAND_CATEGORIES`/`CATEGORY_ORDER` in `layout_help.py` stay hardcoded module-level data — not configurable.
- `scrolling_minimap.py`'s `viewport_color` default carries no baked-in alpha/opacity — if a caller wants transparency they bake it into the hex string they pass in.
- `scrolling_minimap.py`'s aspect-ratio fallback (`_content_width`) now tries the live qtile instance's `current_screen` dimensions before falling back to a hardcoded `16/9`/`DEFAULT_ASPECT_RATIO` constant, which is now used only when `qtile` itself is `None` (the unit-test path).
- Run tests via `cd qtile && .venv/bin/pytest tests/... -v`.
- Final success criterion: `cd qtile && .venv/bin/pytest` passes with the same test count as before this plan (133 as of this plan's first commit — expect it to grow, since new tests are added for the `qtile.current_screen` aspect-ratio fallback), and `cd qtile && .venv/bin/python3 -c "import config"` succeeds without `ImportError`.

---

### Task 1: `LayoutHelpPopup` (`qconfig/popups/layout_help.py`)

**Files:**
- Modify: `qtile/qconfig/popups/layout_help.py` (full rewrite)
- Modify: `qtile/tests/popups/test_layout_help.py` (full rewrite)

**Interfaces:**
- Produces: `LayoutHelpPopup` class with `defaults` = `row_height` (26), `margin` (10), `popup_width` (420), `foreground` (`'#ffffff'`), `background` (`'#000000'`), `accent` (`'#ffff00'`); `.show()` method returning the invoked `LazyCall`. Consumed by Task 4.
- `format_key_combo`, `scan_layout_keys`, `_group_by_category`, `COMMAND_CATEGORIES`, `CATEGORY_ORDER` stay as module-level functions/data, unchanged — no other task depends on them changing.

- [ ] **Step 1: Replace `qtile/qconfig/popups/layout_help.py` in full**

```python
from __future__ import annotations

from libqtile.config import Key
from libqtile.configurable import Configurable
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText

MOD_DISPLAY = {'mod4': 'mod'}


def format_key_combo(modifiers: list[str], key: str) -> str:
    """Render a Key's modifiers + key as a human-readable combo string,
    e.g. (['mod4', 'shift'], 'j') -> 'mod+shift+j'."""
    parts = [MOD_DISPLAY.get(m, m) for m in modifiers] + [key]
    return '+'.join(parts)


def scan_layout_keys(keys: list[Key]) -> list[tuple[str, str]]:
    """Scan a list of Key objects for lazy.layout.X() calls (identified by
    their command-graph selector targeting the current layout) and return
    (human_key_combo, command_name) pairs."""
    pairs: list[tuple[str, str]] = []
    for k in keys:
        combo = format_key_combo(k.modifiers, k.key)
        for cmd in k.commands:
            if cmd.selectors == [('layout', None)]:
                pairs.append((combo, cmd.name))
    return pairs


COMMAND_CATEGORIES: dict[str, str] = {
    'left': 'Focus',
    'right': 'Focus',
    'up': 'Focus',
    'down': 'Focus',
    'next': 'Focus',
    'previous': 'Focus',
    'toggle_center_focus': 'Focus',

    'shuffle_left': 'Move / Reorder',
    'shuffle_right': 'Move / Reorder',
    'shuffle_up': 'Move / Reorder',
    'shuffle_down': 'Move / Reorder',
    'move_up': 'Move / Reorder',
    'move_down': 'Move / Reorder',
    'move_to_start': 'Move / Reorder',
    'move_to_end': 'Move / Reorder',

    'grow_width': 'Resize',
    'shrink_width': 'Resize',
    'reset_width': 'Resize',
    'grow': 'Resize',
    'shrink': 'Resize',
    'increase_ratio': 'Resize',
    'decrease_ratio': 'Resize',
    'increase_nmaster': 'Resize',
    'decrease_nmaster': 'Resize',
    'maximize': 'Resize',
    'normalize': 'Resize',
    'bulk_grow_width': 'Resize',
    'bulk_shrink_width': 'Resize',

    'add': 'Structure',
    'delete': 'Structure',
}

CATEGORY_ORDER = ['Focus', 'Move / Reorder', 'Resize', 'Structure', 'Other']


def _group_by_category(
    bindings: list[tuple[str, str]],
) -> list[tuple[str, list[tuple[str, str]]]]:
    """Group (combo, name) pairs by category, preserving each pair's
    original order within its category and CATEGORY_ORDER across
    categories. Categories with no bindings are omitted."""
    groups: dict[str, list[tuple[str, str]]] = {cat: [] for cat in CATEGORY_ORDER}
    for combo, name in bindings:
        category = COMMAND_CATEGORIES.get(name, 'Other')
        if category not in groups:
            category = 'Other'
        groups[category].append((combo, name))
    return [(cat, items) for cat, items in groups.items() if items]


class LayoutHelpPopup(Configurable):
    """Build and show the mod+slash layout-keybinding-help popup."""

    defaults = [
        ("row_height", 26, "Height of each row in the popup"),
        ("margin", 10, "Margin around the popup's edge"),
        ("popup_width", 420, "Width of the popup"),
        ("foreground", "#ffffff", "Text colour"),
        ("background", "#000000", "Popup background colour"),
        ("accent", "#ffff00", "Category header colour, popup border colour, and title hover colour"),
    ]

    def __init__(self, **config):
        Configurable.__init__(self, **config)
        self.add_defaults(LayoutHelpPopup.defaults)
        self._cache: dict[str, list[tuple[str, str]]] = {}
        self._popup: PopupGridLayout | None = None

    def _pairs(self, qtile) -> list[tuple[str, str]]:
        if 'pairs' not in self._cache:
            self._cache['pairs'] = scan_layout_keys(qtile.config.keys)
        return self._cache['pairs']

    def _build_popup(self, qtile, layout, bindings: list[tuple[str, str]]) -> PopupGridLayout:
        title = type(layout).__name__
        grouped = _group_by_category(bindings)

        controls = [
            PopupText(
                text=title,
                row=0, col=0,
                h_align='center',
                fontsize=14,
                foreground=self.foreground,
                # Force this control focusable so the popup grabs keyboard focus
                # (PopupGridLayout only wires up Escape/keyboard handling when it
                # has at least one focusable control) while keeping the focus
                # highlight invisible against the popup's own background.
                can_focus=True,
                highlight=self.background,
            ),
        ]

        row = 1
        if grouped:
            for category, items in grouped:
                controls.append(
                    PopupText(
                        text=category.upper(),
                        row=row, col=0,
                        h_align='left',
                        fontsize=11,
                        foreground=self.accent,
                    )
                )
                row += 1
                for combo, name in items:
                    controls.append(
                        PopupText(
                            text=f'{combo:<20}{name}',
                            row=row, col=0,
                            h_align='left',
                            fontsize=12,
                            font='monospace',
                            foreground=self.foreground,
                        )
                    )
                    row += 1
        else:
            controls.append(
                PopupText(
                    text='No layout-specific bindings.',
                    row=row, col=0,
                    h_align='center',
                    fontsize=12,
                    foreground=self.foreground,
                )
            )
            row += 1

        rows = row

        return PopupGridLayout(
            qtile,
            rows=rows,
            cols=1,
            width=self.popup_width,
            height=rows * self.row_height + 2 * self.margin,
            margin=self.margin,
            background=self.background,
            border=self.accent,
            border_width=2,
            controls=controls,
        )

    def show(self):
        """Build the mod+slash callback. Scans qtile.config.keys once
        (cached on this instance) and, on each call, filters by the
        active layout's supported commands, builds a fresh popup, and
        shows it -- or, if a popup from a previous call is still open,
        closes it instead (toggle behaviour)."""

        @lazy.function
        def _show(qtile):
            popup = self._popup
            if popup is not None and not popup._killed:
                popup.kill()
                self._popup = None
                return

            layout = qtile.current_screen.group.layout
            supported = set(layout.commands())
            bindings = [(combo, name) for combo, name in self._pairs(qtile) if name in supported]

            popup = self._build_popup(qtile, layout, bindings)
            self._popup = popup
            popup.show(centered=True)

        return _show()
```

- [ ] **Step 2: Replace `qtile/tests/popups/test_layout_help.py` in full**

```python
from libqtile.config import Key
from libqtile.lazy import lazy

from qconfig.popups import layout_help
from qconfig.popups.layout_help import LayoutHelpPopup, _group_by_category


class FakeLayout:
    def __init__(self, commands):
        self._commands = commands

    def commands(self):
        return self._commands


class ScrollingRowsStub(FakeLayout):
    pass


def test_format_key_combo_substitutes_mod4_with_mod():
    assert layout_help.format_key_combo(['mod4'], 'h') == 'mod+h'


def test_format_key_combo_preserves_other_modifiers():
    assert layout_help.format_key_combo(['mod4', 'shift'], 'j') == 'mod+shift+j'


def test_format_key_combo_no_modifiers():
    assert layout_help.format_key_combo([], 'space') == 'space'


def test_scan_layout_keys_extracts_layout_targeted_commands():
    keys = [
        Key(['mod4'], 'h', lazy.layout.left()),
        Key(['mod4'], 'w', lazy.window.kill()),
        Key(['mod4'], 'equal', lazy.layout.increase_ratio(), lazy.layout.grow_width()),
    ]
    pairs = layout_help.scan_layout_keys(keys)
    assert ('mod+h', 'left') in pairs
    assert ('mod+equal', 'increase_ratio') in pairs
    assert ('mod+equal', 'grow_width') in pairs
    assert not any(name == 'kill' for _combo, name in pairs)
    assert len(pairs) == 3


def test_scan_layout_keys_ignores_non_layout_lazy_calls():
    keys = [
        Key(['mod4'], 'Left', lazy.screen.prev_group()),
        Key(['mod4', 'control'], 'q', lazy.spawn('true')),
    ]
    assert layout_help.scan_layout_keys(keys) == []


def test_filtering_by_layout_commands_selects_relevant_bindings():
    keys = [
        Key(['mod4'], 'h', lazy.layout.left()),
        Key(['mod4'], 't', lazy.layout.toggle_split()),
    ]
    pairs = layout_help.scan_layout_keys(keys)
    supported = {'left', 'right', 'up', 'down'}
    filtered = [(combo, name) for combo, name in pairs if name in supported]
    assert filtered == [('mod+h', 'left')]


def test_build_popup_title_is_layout_class_name():
    layout = ScrollingRowsStub([])
    popup = LayoutHelpPopup()._build_popup(None, layout, [])
    assert popup.controls[0].text == 'ScrollingRowsStub'


def test_build_popup_row_count_for_populated_bindings():
    layout = ScrollingRowsStub(['left', 'right'])
    bindings = [('mod+h', 'left'), ('mod+l', 'right')]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    # title + one "Focus" category header + 2 bindings
    assert popup.rows == 4


def test_build_popup_empty_state_fallback():
    layout = ScrollingRowsStub([])
    popup = LayoutHelpPopup()._build_popup(None, layout, [])
    assert popup.rows == 2
    assert popup.controls[1].text == 'No layout-specific bindings.'


def test_build_popup_groups_bindings_by_category():
    layout = ScrollingRowsStub(['left', 'shuffle_left', 'grow_width'])
    bindings = [
        ('mod+shift+h', 'shuffle_left'),
        ('mod+equal', 'grow_width'),
        ('mod+h', 'left'),
    ]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == [
        'ScrollingRowsStub',
        'FOCUS',
        f'{"mod+h":<20}left',
        'MOVE / REORDER',
        f'{"mod+shift+h":<20}shuffle_left',
        'RESIZE',
        f'{"mod+equal":<20}grow_width',
    ]
    assert popup.rows == len(texts)


def test_build_popup_omits_empty_categories():
    layout = ScrollingRowsStub(['grow_width'])
    bindings = [('mod+equal', 'grow_width')]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == ['ScrollingRowsStub', 'RESIZE', f'{"mod+equal":<20}grow_width']
    assert 'FOCUS' not in texts
    assert 'MOVE / REORDER' not in texts


def test_build_popup_unmapped_command_falls_to_other():
    layout = ScrollingRowsStub(['some_future_command'])
    bindings = [('mod+z', 'some_future_command')]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == ['ScrollingRowsStub', 'OTHER', f'{"mod+z":<20}some_future_command']


def test_group_by_category_guards_against_invalid_category_value():
    """Verify that if a category value in COMMAND_CATEGORIES doesn't exist
    in CATEGORY_ORDER, it falls back to 'Other' rather than raising KeyError."""
    bindings = [('mod+x', 'test_cmd')]

    original_categories = layout_help.COMMAND_CATEGORIES.copy()
    try:
        layout_help.COMMAND_CATEGORIES['test_cmd'] = 'InvalidCategory'
        result = _group_by_category(bindings)
        assert len(result) == 1
        assert result[0][0] == 'Other'
        assert result[0][1] == [('mod+x', 'test_cmd')]
    finally:
        layout_help.COMMAND_CATEGORIES.clear()
        layout_help.COMMAND_CATEGORIES.update(original_categories)


def test_build_popup_uses_configured_colors_and_sizing():
    popup_config = LayoutHelpPopup(margin=20, row_height=30, popup_width=500, foreground='#123456')
    layout = ScrollingRowsStub([])
    popup = popup_config._build_popup(None, layout, [])
    assert popup.margin == 20
    assert popup.width == 500
    assert popup.height == popup.rows * 30 + 2 * 20
    assert popup.controls[0].foreground == '#123456'


class FakeConfig:
    def __init__(self, keys):
        self.keys = keys


class FakeQtile:
    def __init__(self, keys):
        self.config = FakeConfig(keys)


def test_pairs_reads_keys_from_qtile_config_not_a_module_import():
    keys = [Key(['mod4'], 'h', lazy.layout.left())]
    qtile = FakeQtile(keys)
    popup_config = LayoutHelpPopup()
    pairs = popup_config._pairs(qtile)
    assert ('mod+h', 'left') in pairs


def test_pairs_caches_after_first_call():
    keys = [Key(['mod4'], 'h', lazy.layout.left())]
    qtile = FakeQtile(keys)
    popup_config = LayoutHelpPopup()
    first = popup_config._pairs(qtile)
    # Mutate the source keys after caching -- cached result must not change.
    qtile.config.keys = []
    second = popup_config._pairs(qtile)
    assert first == second == [('mod+h', 'left')]
```

- [ ] **Step 3: Run the tests**

Run: `cd qtile && .venv/bin/pytest tests/popups/test_layout_help.py -v`
Expected: 16 tests, all PASS (13 existing + 3 new: `test_build_popup_uses_configured_colors_and_sizing`, `test_pairs_reads_keys_from_qtile_config_not_a_module_import`, `test_pairs_caches_after_first_call`).

- [ ] **Step 4: Commit**

```bash
git add qtile/qconfig/popups/layout_help.py qtile/tests/popups/test_layout_help.py
git commit -m "Convert LayoutHelpPopup to a Configurable class"
```

---

### Task 2: `ScrollingMinimapPopup` (`qconfig/popups/scrolling_minimap.py`)

**Files:**
- Modify: `qtile/qconfig/popups/scrolling_minimap.py` (full rewrite)
- Modify: `qtile/tests/popups/test_scrolling_minimap.py` (full rewrite)

**Interfaces:**
- Consumes: `qconfig.scrolling.Scrolling` (unchanged, from earlier work).
- Produces: `ScrollingMinimapPopup` class with `defaults` = `screen_height` (60), `margin` (15), `gap` (4), `x_offset` (-9), `y_offset` (47), `window_inset` (4), `focused_color` (`'#ffffff'`), `row_focus_color` (`'#ffffff'`), `unfocused_color` (`'#000000'`), `viewport_color` (`'#ffffff'`), `background` (`'#000000'`), `border` (`'#ffffff'`); `.show()` method. Consumed by Task 4. `build_minimap_geometry`, `RowGeometry`, `_fractions_to_spans`, `_content_width`, `DEFAULT_ASPECT_RATIO` stay module-level, unchanged in shape except `_content_width` gains an optional `qtile` parameter.

- [ ] **Step 1: Replace `qtile/qconfig/popups/scrolling_minimap.py` in full**

```python
from __future__ import annotations

from dataclasses import dataclass

from libqtile import hook
from libqtile.configurable import Configurable
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupAbsoluteLayout, PopupText

from qconfig.scrolling import Scrolling


@dataclass
class RowGeometry:
    """One Scrolling row's render data for the minimap.

    segments: (width_fraction, is_row_focus) per column, in order.
        is_row_focus marks that row's own remembered active_column --
        independent of is_active_row -- so the popup can distinguish
        "this row's last-focused column" (accent colour) from "the
        layout's truly active column" (foreground colour): the two
        coincide only when is_active_row is also true.
    is_active_row: whether this is the layout's currently active row.
    viewport: (start_fraction, end_fraction), in units of one real
        screen width, of the row that's currently visible on the real
        screen -- end - start is always exactly 1.0, since the real
        screen always shows exactly one screen's worth of the row
        regardless of how much content that row has (including none,
        for the trailing empty row while it's the active row). Only
        ever set on the active row, and only once the layout has been
        configured against a real screen at least once.
    """
    segments: list[tuple[float, bool]]
    is_active_row: bool
    viewport: tuple[float, float] | None


def build_minimap_geometry(layout: Scrolling) -> list[RowGeometry]:
    """Pure function: derive per-row column-width fractions, each row's
    own remembered focused column, and (for the active row only) the
    visible viewport span, from a Scrolling layout's current state.
    Touches no qtile_extras/X APIs, so it's fully unit-testable."""
    result: list[RowGeometry] = []
    for i, row in enumerate(layout.rows):
        is_active = i == layout.active_row_index
        segments = [
            (col.width_fraction, col is row.active_column)
            for col in row.columns
        ]

        viewport = None
        if is_active and layout._screen_rect is not None:
            screen_width = layout._screen_rect.width
            if screen_width > 0:
                start = row.x_offset / screen_width
                viewport = (start, start + 1.0)

        result.append(RowGeometry(segments=segments, is_active_row=is_active, viewport=viewport))
    return result


def _fractions_to_spans(fractions: list[float], total_width: int) -> list[tuple[int, int]]:
    """Convert width fractions (relative to `total_width` == one full
    screen width) into (pixel_offset, pixel_width) pairs. Fractions
    aren't required to sum to 1 -- if they sum to less, the returned
    spans end short of total_width; if more, they extend past it (the
    caller draws unclipped, so anything past the popup's own bounds is
    naturally cut off, matching a row with more than one screen's worth
    of columns). Rounds the running cumulative sum at each boundary
    (rather than rounding each fraction independently) so per-segment
    rounding error can't leave gaps or overlaps between adjacent
    segments, regardless of what the fractions sum to."""
    spans = []
    cumulative = 0.0
    prev_px = 0
    for frac in fractions:
        cumulative += frac
        next_px = round(cumulative * total_width)
        spans.append((prev_px, next_px - prev_px))
        prev_px = next_px
    return spans


# Last-resort width/height aspect ratio, used only when the layout has
# never been configured against a real screen AND no live qtile instance
# is available to ask either (e.g. the qtile=None path unit tests use).
DEFAULT_ASPECT_RATIO = 16 / 9


def _content_width(layout: Scrolling, screen_height: int, qtile=None) -> int:
    """The popup's content width, derived from the fixed `screen_height`
    and the real screen's aspect ratio -- e.g. an ultrawide monitor
    produces a proportionally wider popup at the same row height,
    instead of squashing row height to fit a fixed popup width. Prefers
    the layout's own last-configured screen; if that's not available yet,
    falls back to the live qtile instance's current screen; only falls
    back to DEFAULT_ASPECT_RATIO if neither is available."""
    screen_rect = layout._screen_rect
    if screen_rect is not None and screen_rect.height > 0:
        aspect_ratio = screen_rect.width / screen_rect.height
    elif qtile is not None and qtile.current_screen.height > 0:
        aspect_ratio = qtile.current_screen.width / qtile.current_screen.height
    else:
        aspect_ratio = DEFAULT_ASPECT_RATIO
    return max(1, round(screen_height * aspect_ratio))


class ScrollingMinimapPopup(Configurable):
    """Build and show the mod+grave Scrolling-layout minimap popup."""

    defaults = [
        ("screen_height", 60, "Fixed pixel height each row's track represents -- one real screen height"),
        ("margin", 15, "Margin around the popup's edge"),
        ("gap", 4, "Gap between rows, and between columns within a row"),
        ("x_offset", -9, "Horizontal popup offset relative to the bar"),
        ("y_offset", 47, "Vertical popup offset relative to the bar"),
        ("window_inset", 4, "Vertical inset for column rectangles, so the viewport block peeks out above/below them"),
        ("focused_color", "#ffffff", "Colour of the layout's truly active column"),
        ("row_focus_color", "#ffffff", "Colour of another row's own remembered focus"),
        ("unfocused_color", "#000000", "Colour of every other column"),
        ("viewport_color", "#ffffff", "Colour of the viewport indicator block (bake in your own alpha/opacity if desired)"),
        ("background", "#000000", "Popup background colour"),
        ("border", "#ffffff", "Popup border colour"),
    ]

    def __init__(self, **config):
        Configurable.__init__(self, **config)
        self.add_defaults(ScrollingMinimapPopup.defaults)
        self._popup = None
        self._layout = None
        self._qtile = None

    def _viewport_control(self, name, viewport, band_top, screen_width, track_height):
        """A low-opacity block spanning exactly one screen's width,
        positioned at `viewport`'s start (in units of screen_width)."""
        start, end = viewport
        v_start = round(start * screen_width)
        v_end = round(end * screen_width)
        return PopupText(
            text='',
            name=name,
            pos_x=self.margin + v_start, pos_y=band_top,
            width=max(1, v_end - v_start), height=track_height,
            background=self.viewport_color,
        )

    def _build_popup(self, qtile, layout: Scrolling) -> PopupAbsoluteLayout:
        """Build a popup showing every row of `layout`. Rebuilt from
        scratch on every change rather than redrawn in place --
        qtile_extras popups can't reflow after they're shown, the same
        constraint the calendar popup's month-paging hit."""
        all_geometry = build_minimap_geometry(layout)
        # The trailing empty row is only worth showing while the screen is
        # actually scrolled onto it (i.e. it's the active row) -- otherwise
        # it's just an empty placeholder nobody's looking at.
        geometry = [row_geo for row_geo in all_geometry if row_geo.segments or row_geo.is_active_row]
        total_rows = max(1, len(geometry))
        track_height = self.screen_height
        # screen_width is the fixed "one real screen" reference that column
        # fractions scale against -- unlike content_width below, it never
        # changes with row content, so a 50%-wide window is always half of
        # screen_width regardless of what else is in its row.
        screen_width = _content_width(layout, track_height, qtile)
        # The popup itself must be wide enough to show every row in full --
        # a row summing to more than one screen (e.g. 3 half-width windows)
        # needs a wider popup, not clipped content. content_width is sized
        # to the widest row (falling back to one screen for rows that don't
        # exceed it).
        widest_row_fraction = max(
            [1.0] + [sum(frac for frac, _ in row_geo.segments) for row_geo in geometry]
        )
        content_width = round(widest_row_fraction * screen_width)
        popup_width = content_width + 2 * self.margin
        popup_height = 2 * self.margin + total_rows * track_height + (total_rows - 1) * self.gap

        controls = []
        for i, row_geo in enumerate(geometry):
            band_top = self.margin + i * (track_height + self.gap)

            if not row_geo.segments:
                # Only reachable when this is the active row (see the
                # filter above) -- no columns to draw, so just the yellow
                # "screen" block itself, with no background behind it.
                if row_geo.viewport is not None:
                    controls.append(self._viewport_control(
                        f'row{i}_viewport', row_geo.viewport, band_top, screen_width, track_height,
                    ))
                continue

            # width_fraction is already a fraction of screen_width, so this
            # scales each column against a fixed "one screen" reference --
            # deliberately NOT normalized to the row's own total. A row
            # whose columns sum to less than one screen (e.g. a single
            # window at 50%) draws shorter than a full screen's width, not
            # stretched to fill it; a row summing to more than one screen
            # draws its full extent too, since content_width/popup_width
            # above were sized to fit it.
            fractions = [frac for frac, _ in row_geo.segments]
            spans = _fractions_to_spans(fractions, screen_width)

            if row_geo.viewport is not None:
                # Added before the column controls so it sits behind them.
                controls.append(self._viewport_control(
                    f'row{i}_viewport', row_geo.viewport, band_top, screen_width, track_height,
                ))

            for j, ((_frac, is_row_focus), (x_offset, span_width)) in enumerate(zip(row_geo.segments, spans)):
                if is_row_focus and row_geo.is_active_row:
                    color = self.focused_color  # the layout's truly active window
                elif is_row_focus:
                    color = self.row_focus_color  # this row's own remembered focus
                else:
                    color = self.unfocused_color
                controls.append(PopupText(
                    text='',
                    name=f'row{i}_col{j}',
                    pos_x=self.margin + x_offset + self.gap // 2, pos_y=band_top + self.window_inset,
                    width=max(1, span_width - self.gap), height=max(1, track_height - 2 * self.window_inset),
                    background=color,
                ))

        return PopupAbsoluteLayout(
            qtile,
            width=popup_width,
            height=popup_height,
            margin=self.margin,
            background=self.background,
            border=self.border,
            border_width=2,
            close_on_click=False,
            # Nothing in this popup is focusable or keyboard-navigable, so
            # don't let it grab X input focus or subscribe the
            # client_focus/focus_change hooks that show()'s default
            # keyboard_navigation=True path uses -- those hooks call
            # self.kill() on any focus change other than the popup's own
            # window, which would otherwise fight every Scrolling navigation
            # command (each one calls self.group.focus(...), which fires
            # focus_change, before _notify_change() gets a chance to rebuild
            # the popup).
            keyboard_navigation=False,
            # No control here is focusable, so nothing routes through our
            # own _close() cleanup (change-listener/hook teardown) except
            # the mod+grave toggle itself. Without this, the popup's
            # default keymap still closes on Escape directly (killing the
            # X window without telling show() about it), so self._popup
            # and the registered change listener would go stale -- the
            # very next Scrolling state change would silently rebuild and
            # re-show a popup the user just closed. Kept as belt-and-braces
            # alongside keyboard_navigation=False above.
            keymap={'close': []},
            controls=controls,
        )

    def show(self):
        """Build the mod+grave callback. Toggle behaviour: closing an
        open popup on a second press. While open, the popup registers
        itself as the active Scrolling instance's change listener and
        rebuilds on every change, and auto-closes if you cycle to a
        different layout."""

        def _redraw() -> None:
            layout = self._layout
            qtile = self._qtile
            old_popup = self._popup

            popup = self._build_popup(qtile, layout)
            self._popup = popup
            popup.show(x=self.x_offset, y=self.y_offset, relative_to=3, relative_to_bar=False)

            if old_popup is not None:
                old_popup.kill()

        def _on_layout_change(new_layout, group) -> None:
            if self._layout is not None and new_layout is not self._layout:
                _close()

        def _close() -> None:
            layout = self._layout
            popup = self._popup
            if layout is not None:
                layout.clear_change_listener()
            if popup is not None and not popup._killed:
                popup.kill()
            hook.unsubscribe.layout_change(_on_layout_change)
            self._popup = None
            self._layout = None
            self._qtile = None

        @lazy.function
        def _show(qtile):
            popup = self._popup
            if popup is not None and not popup._killed:
                _close()
                return

            layout = qtile.current_screen.group.layout
            if not isinstance(layout, Scrolling):
                return

            self._layout = layout
            self._qtile = qtile
            layout.set_change_listener(_redraw)
            hook.subscribe.layout_change(_on_layout_change)
            _redraw()

        return _show()
```

- [ ] **Step 2: Replace `qtile/tests/popups/test_scrolling_minimap.py` in full**

```python
from libqtile.config import ScreenRect

from qconfig.popups import scrolling_minimap as minimap_popup
from qconfig.popups.scrolling_minimap import ScrollingMinimapPopup
from qconfig import scrolling

SCREEN = ScreenRect(0, 0, 1200, 800)


class FakeWindow:
    def __init__(self, name):
        self.name = name
        self.has_focus = False
        self.hidden = None
        self.x = self.y = self.width = self.height = self.borderwidth = None
        self.bordercolor = None

    def place(self, x, y, width, height, borderwidth, bordercolor, margin=None):
        self.x, self.y, self.width, self.height = x, y, width, height
        self.borderwidth, self.bordercolor = borderwidth, bordercolor

    def hide(self):
        self.hidden = True

    def unhide(self):
        self.hidden = False


class FakeGroup:
    def __init__(self):
        self.current_window = None
        self.layout = None

    def focus(self, win, warp=True):
        if self.layout:
            self.layout.focus(win)
        self.current_window = win

    def layout_all(self):
        pass


def make_layout():
    layout = scrolling.Scrolling()
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    return layout


def render(layout, windows, screen_rect=SCREEN):
    layout.layout(windows, screen_rect)


def test_geometry_reports_one_entry_per_row_including_trailing_empty():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert len(geometry) == 2
    assert geometry[1].segments == []
    assert geometry[1].is_active_row is False


def test_geometry_reports_segment_fractions_and_focused_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].segments == [(0.5, False), (0.5, True)]
    assert geometry[0].is_active_row is True


def test_geometry_reports_each_rows_own_remembered_focus_even_when_inactive():
    """Row 0 still has its own active_column (each row tracks one
    independently) even though it isn't the layout's active row -- the
    popup uses is_active_row alongside this to tell "this row's own
    remembered focus" (accent colour) apart from "the layout's truly
    active column" (foreground colour)."""
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    layout.add_client(a)
    layout.add_client(b)
    layout.active_row_index = 1
    layout.add_client(c)
    render(layout, [a, b, c])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].is_active_row is False
    assert geometry[0].segments == [(0.5, False), (0.5, True)]
    assert geometry[1].is_active_row is True


def test_geometry_marks_the_correct_row_active():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].is_active_row is False
    assert geometry[1].is_active_row is True


def test_geometry_has_no_viewport_before_the_layout_is_ever_configured():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    # No render() call: layout._screen_rect is still None.

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].viewport is None


def test_geometry_has_no_viewport_on_inactive_rows():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].viewport is None
    assert geometry[1].viewport is not None


def test_geometry_viewport_reflects_scroll_position():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(3)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)

    geometry = minimap_popup.build_minimap_geometry(layout)

    # 3 columns * 0.5 * 1200px = 600px each, total row width 1800px.
    # After scrolling to the 3rd column, x_offset == 600. Screen width
    # is 1200px, so start == 600/1200 == 0.5 screens, and the viewport
    # always spans exactly one screen (end == start + 1.0).
    assert geometry[0].viewport == (600 / 1200, 600 / 1200 + 1.0)


def test_geometry_has_a_full_screen_viewport_on_an_active_empty_trailing_row():
    """Scrolled onto the trailing empty row -- there are no columns,
    but the real screen still shows exactly one screen's worth of
    (empty) space there, so it still gets a viewport."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    render(layout, [a])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[1].is_active_row is True
    assert geometry[1].viewport == (0.0, 1.0)


def test_fractions_to_spans_sums_exactly_to_total_cols():
    spans = minimap_popup._fractions_to_spans([1 / 3, 1 / 3, 1 / 3], 100)
    assert sum(span for _, span in spans) == 100


def test_fractions_to_spans_has_no_gaps_or_overlaps():
    spans = minimap_popup._fractions_to_spans([0.5, 0.3, 0.2], 100)
    offset = 0
    for col_offset, col_span in spans:
        assert col_offset == offset
        offset += col_span
    assert offset == 100


def test_fractions_to_spans_single_full_width_column():
    spans = minimap_popup._fractions_to_spans([1.0], 100)
    assert spans == [(0, 100)]


def test_fractions_to_spans_does_not_require_the_sum_to_be_one():
    # Half a screen: ends at 50, not stretched to fill total_width.
    assert minimap_popup._fractions_to_spans([0.5], 100) == [(0, 50)]
    # Two screens: extends to 200, past total_width, uncapped.
    spans = minimap_popup._fractions_to_spans([1.0, 1.0], 100)
    assert spans == [(0, 100), (100, 100)]


def test_build_popup_omits_the_inactive_trailing_empty_row_from_height():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # trailing empty row exists but isn't active

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    track_height = popup_config.screen_height
    expected_height = 2 * popup_config.margin + track_height
    assert popup.height == expected_height


def test_build_popup_makes_one_band_per_visible_scrolling_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    track_height = popup_config.screen_height
    # 2 populated Scrolling rows, both shown regardless of which is active.
    expected_height = 2 * popup_config.margin + 2 * track_height + popup_config.gap
    assert popup.height == expected_height


def test_content_width_matches_the_real_screens_aspect_ratio():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # SCREEN = ScreenRect(0, 0, 1200, 800)

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height)

    assert width == round(screen_height * (1200 / 800))


def test_content_width_falls_back_to_a_default_aspect_before_any_configure():
    layout = make_layout()

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height)

    assert width == round(screen_height * minimap_popup.DEFAULT_ASPECT_RATIO)


class FakeScreen:
    def __init__(self, width, height):
        self.width = width
        self.height = height


class FakeQtile:
    def __init__(self, screen):
        self.current_screen = screen


def test_content_width_prefers_live_qtile_current_screen_before_layout_configured():
    """Before the layout has ever been configured against a real screen,
    a live qtile instance's actual current screen dimensions should be
    used instead of the hardcoded DEFAULT_ASPECT_RATIO guess."""
    layout = make_layout()
    qtile = FakeQtile(FakeScreen(1600, 900))

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height, qtile)

    assert width == round(screen_height * (1600 / 900))


def test_content_width_prefers_the_layouts_own_configured_screen_over_qtiles():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # SCREEN = ScreenRect(0, 0, 1200, 800)
    qtile = FakeQtile(FakeScreen(1600, 900))  # different from the layout's own screen

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height, qtile)

    assert width == round(screen_height * (1200 / 800))


def test_build_popup_scales_columns_to_true_screen_width_not_the_row_total():
    """width_fraction is a fraction of one screen width, and
    content_width represents exactly one screen -- a single window at
    50% must draw at half of content_width, not stretched to fill the
    whole row, so the popup shows real proportions rather than
    normalizing every row to look "full" regardless of how much of the
    screen its windows actually occupy."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.shrink_width()  # 1/3 preset
    render(layout, [a])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    content_width = minimap_popup._content_width(layout, popup_config.screen_height)
    col = next(c for c in popup.controls if c.name == "row0_col0")
    span_width = round((1 / 3) * content_width)
    assert col.width == max(1, span_width - popup_config.gap)


def test_build_popup_colors_focus_by_row_activeness():
    """The layout's truly active column (active row + row's own focus)
    uses focused_color; another row's own remembered focus uses
    row_focus_color; everything else uses unfocused_color."""
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    layout.add_client(a)
    layout.add_client(b)
    layout.active_row_index = 1
    layout.add_client(c)
    render(layout, [a, b, c])

    popup_config = ScrollingMinimapPopup(
        focused_color='#111111', row_focus_color='#222222', unfocused_color='#333333',
    )
    popup = popup_config._build_popup(None, layout)

    row0_col0 = next(c for c in popup.controls if c.name == "row0_col0")
    row0_col1 = next(c for c in popup.controls if c.name == "row0_col1")
    row1_col0 = next(c for c in popup.controls if c.name == "row1_col0")

    assert row0_col0.background == '#333333'
    assert row0_col1.background == '#222222'
    assert row1_col0.background == '#111111'


def test_build_popup_expands_to_fit_a_row_wider_than_one_screen():
    """A row of 4 default-width (0.5) columns sums to 2.0 screens --
    the popup must widen to show every column in full, not clip
    anything past a single screen's width."""
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
    render(layout, windows)

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    screen_width = minimap_popup._content_width(layout, popup_config.screen_height)
    expected_content_width = round(2.0 * screen_width)
    assert popup.width == expected_content_width + 2 * popup_config.margin

    col_controls = sorted(
        (c for c in popup.controls if c.name.startswith("row0_col")),
        key=lambda c: c.pos_x,
    )
    last = col_controls[-1]
    # The last column ends at (or before) the popup's own right edge --
    # nothing is clipped past the popup's bounds.
    assert last.pos_x + last.width <= popup.width - popup_config.margin


def test_build_popup_control_count_matches_columns_plus_viewport():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])
    layout.right()
    render(layout, [a, b])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    # Row 0: 2 column segments + 1 viewport background block (it's
    # active and has columns). Row 1 (trailing empty, inactive): hidden.
    assert len(popup.controls) == 2 + 1


def test_build_popup_draws_viewport_as_a_background_block_behind_columns():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    viewport = next(c for c in popup.controls if c.name == "row0_viewport")
    assert viewport.background == popup_config.viewport_color
    assert viewport.height == popup_config.screen_height
    # Drawn before the column controls, so it sits behind them.
    viewport_index = popup.controls.index(viewport)
    col_index = next(i for i, c in enumerate(popup.controls) if c.name == "row0_col0")
    assert viewport_index < col_index


def test_build_popup_viewport_is_always_exactly_one_screen_wide():
    """A row with a single 1/3-width window has far less content than
    one screen, but the real monitor still shows a full screen's worth
    of (mostly empty) space -- the viewport block must be sized to
    screen_width, not shrunk to fit the row's actual content."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.shrink_width()  # 1/3 preset
    render(layout, [a])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    screen_width = minimap_popup._content_width(layout, popup_config.screen_height)
    viewport = next(c for c in popup.controls if c.name == "row0_viewport")
    assert viewport.width == screen_width


def test_build_popup_disables_escape_close():
    """Escape closing the popup directly (bypassing show()'s own
    _close()) would leak the registered change listener and
    layout_change hook subscription -- see the comment on the
    PopupAbsoluteLayout(...) call in _build_popup."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = ScrollingMinimapPopup()._build_popup(None, layout)

    assert popup.keys['close'] == []


def test_build_popup_disables_keyboard_navigation():
    """Nothing in this popup is focusable/keyboard-navigable -- keeping
    keyboard_navigation off means show() never subscribes the
    client_focus/focus_change hooks that would otherwise kill the popup
    on every Scrolling navigation command (each one calls
    self.group.focus(...), which fires focus_change)."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = ScrollingMinimapPopup()._build_popup(None, layout)

    assert popup.keyboard_navigation is False


def test_build_popup_hides_the_trailing_empty_row_when_inactive():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # active_row_index == 0, row 1 is the trailing empty row

    popup = ScrollingMinimapPopup()._build_popup(None, layout)

    names = {c.name for c in popup.controls}
    assert not any(n.startswith("row1_") for n in names)


def test_build_popup_shows_only_a_viewport_block_for_an_active_empty_row():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    render(layout, [a])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    names = {c.name for c in popup.controls}
    assert "row1_viewport" in names
    assert not any(n.startswith("row1_col") for n in names)
    viewport = next(c for c in popup.controls if c.name == "row1_viewport")
    screen_width = minimap_popup._content_width(layout, popup_config.screen_height)
    assert viewport.width == screen_width


def test_show_is_a_noop_on_a_non_scrolling_layout():
    """Can't easily fake a full qtile.current_screen.group.layout chain
    here without a live qtile instance -- this is exercised end-to-end
    only via manual Xephyr verification. This test just confirms .show()
    returns a callable LazyCall without raising."""
    show_minimap = ScrollingMinimapPopup().show()
    assert show_minimap is not None
```

- [ ] **Step 3: Run the tests**

Run: `cd qtile && .venv/bin/pytest tests/popups/test_scrolling_minimap.py -v`
Expected: 29 tests, all PASS (27 existing + 2 new: `test_content_width_prefers_live_qtile_current_screen_before_layout_configured`, `test_content_width_prefers_the_layouts_own_configured_screen_over_qtiles`).

- [ ] **Step 4: Commit**

```bash
git add qtile/qconfig/popups/scrolling_minimap.py qtile/tests/popups/test_scrolling_minimap.py
git commit -m "Convert ScrollingMinimapPopup to a Configurable class"
```

---

### Task 3: `CalendarPopup` (`qconfig/popups/calendar.py`)

**Files:**
- Modify: `qtile/qconfig/popups/calendar.py` (full rewrite)
- Modify: `qtile/tests/popups/test_calendar.py` (full rewrite)

**Interfaces:**
- Produces: `CalendarPopup` class with `defaults` = `margin` (15), `x_offset` (-9), `y_offset` (47), `title_bar_padding` (6), `title_bar_radius` (8), `fontsize` (18), `mono_font` (`'monospace'`), `month_color` (`'#ffffff'`), `today_color` (`'#ffffff'`), `weekend_color` (`'#ffffff'`), `weekday_color` (`'#ffffff'`), `foreground` (`'#ffffff'`), `background` (`'#000000'`), `alt_background` (`'#111111'`), `border` (`'#ffffff'`), `prev_year_label` (`'«'`), `prev_month_label` (`'‹'`), `next_month_label` (`'›'`), `next_year_label` (`'»'`); `.show()` method. Consumed by Task 4. `grid_row_count`, `PAGE_KEYS` stay module-level, unchanged.

- [ ] **Step 1: Replace `qtile/qconfig/popups/calendar.py` in full**

```python
from __future__ import annotations

import calendar
import datetime
import subprocess

from libqtile import hook
from libqtile.backend.x11.xkeysyms import keysyms
from libqtile.configurable import Configurable
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText


def _lighten(hex_color: str, amount: float = 0.15) -> str:
    """Blend hex_color toward white by `amount` (0-1). There's no lighter
    shade in the theme's palette to hover-highlight with, so derive one
    instead of hardcoding an unrelated color."""
    hex_color = hex_color.lstrip('#')
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (int(c + (255 - c) * amount) for c in (r, g, b))
    return f'#{r:02x}{g:02x}{b:02x}'


def _trim_trailing_blank_rows(lines: list[str]) -> list[str]:
    """cal always pads its output to a fixed 6-week-row height with blank
    trailing lines, even for months that only need 4 or 5 weeks. Drop
    that padding so short months don't reserve popup height for weeks
    that don't exist."""
    last = len(lines) - 1
    while last > 0 and not lines[last].strip():
        last -= 1
    return lines[:last + 1]


def grid_row_count(cal_output: str) -> int:
    """Number of lines format_calendar_grid will render for this cal
    output: the header row plus however many week rows the month
    actually needs."""
    lines = cal_output.splitlines()
    if not lines:
        return 0
    return len(_trim_trailing_blank_rows(lines[1:]))


PAGE_KEYS = {
    keysyms['comma']: (-1, 0),
    keysyms['period']: (1, 0),
    keysyms['less']: (0, -1),
    keysyms['greater']: (0, 1),
}

ROW_ORDER = ('prev_year', 'prev_month', 'title', 'next_month', 'next_year')


class _ClickableText(PopupText):
    """A PopupText with a click action: shows a pointer/hand cursor while
    the mouse (not keyboard Tab-focus, which doesn't move the pointer)
    hovers over it. X11 cursors are set per-window, not per-region, so
    this swaps the popup's whole-window cursor as the real pointer
    enters/leaves this control's own hitbox."""

    def mouse_enter(self, x, y):
        super().mouse_enter(x, y)
        self.win.window.set_cursor('hand2')

    def mouse_leave(self, x, y):
        super().mouse_leave(x, y)
        self.win.window.set_cursor('left_ptr')


class _HoverBoldText(_ClickableText):
    """A PopupText that renders bold while focused (mouse-hover or
    keyboard Tab focus both go through focus()/unfocus()), instead of
    qtile_extras's colour-based highlight_method -- there's no built-in
    'bold' highlight_method, so this swaps the rendered markup directly."""

    def focus(self):
        super().focus()
        self.layout.text = f'<b>{self._text}</b>'

    def unfocus(self):
        super().unfocus()
        self.layout.text = self._text


class CalendarPopup(Configurable):
    """Build and show the clock-click calendar popup."""

    defaults = [
        ("margin", 15, "Margin around the popup's edge"),
        ("x_offset", -9, "Horizontal popup offset relative to the bar"),
        ("y_offset", 47, "Vertical popup offset relative to the bar"),
        ("title_bar_padding", 6, "Gap between the title container's edge and its buttons/text"),
        ("title_bar_radius", 8, "Corner rounding of the title container"),
        ("fontsize", 18, "Font size for arrows, title, and day grid"),
        ("mono_font", "monospace", "Day-grid font family"),
        ("month_color", "#ffffff", "Colour of the month/year title text"),
        ("today_color", "#ffffff", "Colour of today's highlighted day number"),
        ("weekend_color", "#ffffff", "Colour of Saturday/Sunday columns"),
        ("weekday_color", "#ffffff", "Colour of Monday-Friday columns and weekday headers"),
        ("foreground", "#ffffff", "Default text colour for arrows and title"),
        ("background", "#000000", "Popup background colour"),
        ("alt_background", "#111111", "Title container background colour"),
        ("border", "#ffffff", "Popup border colour, and title/arrow hover accent colour"),
        ("prev_year_label", '«', "Label for the 'previous year' button"),
        ("prev_month_label", '‹', "Label for the 'previous month' button"),
        ("next_month_label", '›', "Label for the 'next month' button"),
        ("next_year_label", '»', "Label for the 'next year' button"),
    ]

    # Both of these are just the initial construction guess -- real usage
    # (a live qtile instance) immediately overrides them in
    # _fit_popup_to_content with the actual measured content width/height,
    # so their values only matter for the qtile=None path tests use (no
    # real X connection to measure against). Not configurable: not a real
    # user-facing setting.
    _POPUP_WIDTH = 230
    _ROW_HEIGHT = 22
    _TITLE_ROW_SPAN = 1

    def __init__(self, **config):
        Configurable.__init__(self, **config)
        self.add_defaults(CalendarPopup.defaults)
        self.arrow_hover_background = _lighten(self.background)
        self._popup: PopupGridLayout | None = None

    @property
    def _title_body_gap(self) -> int:
        """Gap between the title row and the day grid."""
        return self.margin // 2

    def _format_line(self, line: str, is_header: bool, highlight_day: int | None) -> str:
        line = line.rstrip('\n').ljust(20)
        cells = [line[i * 3:(i + 1) * 3] for i in range(7)]
        out = []

        for col, cell in enumerate(cells):
            is_weekend = col in (0, 6)
            color = self.weekend_color if is_weekend else self.weekday_color

            raw = cell.strip()

            if not raw:
                out.append(cell)
                continue

            if is_header:
                out.append(f'<span foreground="{color}"><b>{cell}</b></span>')
                continue

            if raw.isdigit():
                day = int(raw)
                if highlight_day is not None and day == highlight_day:
                    out.append(f'<b><span foreground="{self.today_color}">{cell}</span></b>')
                else:
                    out.append(f'<span foreground="{color}">{cell}</span>')
            else:
                out.append(cell)

        # Not rstripped: every formatted line must stay the same width so the
        # grid's h_align='center' block-centers consistently across rows --
        # a short trailing week (e.g. the last row of a month) would otherwise
        # shift left/right relative to full rows.
        return ''.join(out)

    def format_month_title(self, month: int, year: int) -> str:
        title = f'{calendar.month_abbr[month]} {year}'
        return f'<span foreground="{self.month_color}"><b>{title}</b></span>'

    def format_calendar_grid(
        self,
        month: int | None = None,
        year: int | None = None,
        today: datetime.date | None = None,
        cal_output: str | None = None,
    ) -> str:
        if today is None:
            today = datetime.date.today()
        if month is None:
            month = today.month
        if year is None:
            year = today.year

        if cal_output is None:
            cal_output = subprocess.check_output(
                ['cal', str(month), str(year)], text=True,
            )

        lines = cal_output.splitlines()
        if not lines:
            return ''

        lines = _trim_trailing_blank_rows(lines[1:])

        is_current_month = (month, year) == (today.month, today.year)
        highlight_day = today.day if is_current_month else None

        grid = '\n'.join(
            self._format_line(line, is_header=(i == 0), highlight_day=highlight_day)
            for i, line in enumerate(lines)
        )
        return f'<span font_desc="{self.mono_font}">{grid}</span>'

    def _fit_popup_to_content(self, popup, qtile) -> None:
        """Resize the popup -- both width and height -- to a consistent
        margin around its actual rendered content, measured from each
        control's real Pango text layout, instead of estimating fixed
        pixel dimensions that drift out of sync whenever fontsize
        changes. Requires a real X connection to measure: a no-op when
        building without one (e.g. tests with qtile=None), which just
        keeps whatever size PopupGridLayout's row/col-based estimate
        produced."""
        if qtile is None:
            return

        popup._configure(qtile)
        by_name = {c.name: c for c in popup.controls}
        body = by_name['body']

        # The grid is monospace and by far the widest control (7 columns of
        # day numbers) -- measure its natural, unwrapped width and size
        # every control's column off of that, so width tracks fontsize
        # the same way height already tracks row count.
        body.layout.reset_width()
        body_width = body.layout.width
        col_width = body_width / 7

        for control in popup.controls:
            control.offsetx = int(control.col * col_width) + self.margin
            control.width = int(control.col_span * col_width)
            control.layout.width = control.width

        new_width = 2 * self.margin + body_width
        popup.popup.width = new_width
        popup.width = new_width

        title_height = by_name['title'].layout.height
        body_height = body.layout.height
        title_bar_height = title_height + 2 * self.title_bar_padding

        title_bg = by_name['title_bg']
        title_bg.offsetx = self.margin
        title_bg.offsety = self.margin
        title_bg.width = new_width - 2 * self.margin
        title_bg.height = title_bar_height

        # Buttons/title are inset from the container's edges by
        # title_bar_padding on every side (not filling the bar) --
        # computed with their own, slightly narrower column width so all
        # 4 arrow buttons stay exactly the same width as each other,
        # rather than only shrinking the outermost two and leaving the
        # inner two full width.
        row0_usable_width = title_bg.width - 2 * self.title_bar_padding
        row0_col_width = row0_usable_width / 7
        for name in ROW_ORDER:
            control = by_name[name]
            control.offsetx = self.margin + self.title_bar_padding + int(control.col * row0_col_width)
            control.width = int(control.col_span * row0_col_width)
            control.layout.width = control.width
            control.offsety = self.margin + self.title_bar_padding
            control.height = title_height

        body.offsety = self.margin + title_bar_height + self._title_body_gap
        body.height = body_height

        new_height = self.margin + title_bar_height + self._title_body_gap + body_height + self.margin
        popup.popup.height = new_height
        popup.height = new_height

    def _arrow(self, text, name, col, callback):
        return _HoverBoldText(
            text=text,
            name=name,
            markup=True,
            row=0, col=col,
            h_align='center',
            v_align='middle',
            fontsize=self.fontsize,
            foreground=self.foreground,
            # Matches title_bg's own colour exactly -- a control's paint()
            # always fills its own background first (falling back to the
            # popup's outer background if unset, which would otherwise punch
            # a dark-navy hole in the container at rest), and since this
            # matches the container underneath, the button's own corner
            # rounding is invisible at rest and only shows on hover, where
            # `highlight`'s different colour makes the rounded chip visible.
            background=self.alt_background,
            highlight=self.arrow_hover_background,
            mouse_callbacks={'Button1': callback},
        )

    def _build_popup(self, qtile, month=None, year=None, on_navigate=None) -> PopupGridLayout:
        """Build a popup sized for exactly one month's grid. Paging
        doesn't redraw this popup in place -- since qtile_extras popups
        don't support reflowing content after they're shown, a month
        with a different number of week rows needs a differently-sized
        window, so _page/_go_to_today call on_navigate(month, year)
        instead, and show() builds and shows a fresh popup for that
        month, then kills this one."""
        today = datetime.date.today()
        if month is None:
            month = today.month
        if year is None:
            year = today.year

        cal_output = subprocess.check_output(
            ['cal', str(month), str(year)], text=True,
        )
        grid_rows = grid_row_count(cal_output)
        total_rows = self._TITLE_ROW_SPAN + grid_rows
        popup_height = 2 * self.margin + total_rows * self._ROW_HEIGHT

        def _navigate(new_month: int, new_year: int) -> None:
            if on_navigate is not None:
                on_navigate(new_month, new_year)

        def _page(delta_months: int = 0, delta_years: int = 0) -> None:
            total = (year * 12 + (month - 1)) + delta_months + delta_years * 12
            new_year, new_month0 = divmod(total, 12)
            _navigate(new_month0 + 1, new_year)

        def _go_to_today() -> None:
            _navigate(today.month, today.year)

        def _arrow_callback(delta_months: int = 0, delta_years: int = 0):
            return lambda: _page(delta_months=delta_months, delta_years=delta_years)

        popup = PopupGridLayout(
            qtile,
            rows=total_rows,
            cols=7,
            width=self._POPUP_WIDTH,
            height=popup_height,
            margin=self.margin,
            background=self.background,
            border=self.border,
            border_width=2,
            close_on_click=False,
            # Without this, PopupGridLayout auto-focuses (and thus
            # hover/focus-highlights) controls[0] -- prev_year -- at
            # construction time, with no real hover involved.
            initial_focus=None,
            # TEMPORARY: disable Escape-to-close so the popup only closes via
            # a clock re-click, to hold it open for screenshots.
            keymap={
                'close': [],
                'left': ['Left', 'h'],
                'right': ['Right', 'l'],
                'up': ['Up', 'j'],
                'down': ['Down', 'k'],
                'select': ['Return', 'space'],
                'step': ['Tab'],
            },
            controls=[
                # Drawn first (bottom layer) -- the shared title-row container
                # background, with the buttons/title painted over it.
                PopupText(
                    text='',
                    name='title_bg',
                    row=0, col=0, col_span=7,
                    background=self.alt_background,
                    highlight_radius=self.title_bar_radius,
                ),
                self._arrow(self.prev_year_label, 'prev_year', 0, _arrow_callback(delta_years=-1)),
                self._arrow(self.prev_month_label, 'prev_month', 1, _arrow_callback(delta_months=-1)),
                _ClickableText(
                    text=self.format_month_title(month, year),
                    name='title',
                    markup=True,
                    row=0, col=2, col_span=3,
                    h_align='center',
                    v_align='middle',
                    fontsize=self.fontsize,
                    foreground=self.foreground,
                    # See the matching comment in _arrow().
                    background=self.alt_background,
                    # Force this control focusable so the popup grabs keyboard
                    # focus (PopupGridLayout only wires up Escape/keyboard
                    # handling when it has at least one focusable control).
                    can_focus=True,
                    # Recolors and gets a lightened background on hover/
                    # keyboard-focus, as a click affordance (matching the
                    # arrow controls' background hover in _arrow()).
                    highlight=self.arrow_hover_background,
                    foreground_highlighted=self.border,
                    # Click the title to jump back to the current month.
                    mouse_callbacks={'Button1': _go_to_today},
                ),
                self._arrow(self.next_month_label, 'next_month', 5, _arrow_callback(delta_months=1)),
                self._arrow(self.next_year_label, 'next_year', 6, _arrow_callback(delta_years=1)),
                PopupText(
                    text=self.format_calendar_grid(month, year, today=today, cal_output=cal_output),
                    name='body',
                    markup=True,
                    row=1, col=0, col_span=7,
                    row_span=grid_rows,
                    h_align='center',
                    v_align='top',
                    fontsize=self.fontsize,
                    foreground=self.foreground,
                ),
            ],
        )
        popup._page = _page
        self._fit_popup_to_content(popup, qtile)
        return popup

    def _wrap_key_press(self, popup, page) -> None:
        """Intercept comma/period/less/greater on the popup's own key
        handler to page months/years, falling through to the original
        handler (Tab/Escape/click-to-select navigation) for every other
        key. Only affects key presses while this popup owns X input
        focus -- never registered as a global qtile Key() binding, so it
        can't swallow typing anywhere else."""
        original = popup.popup.win.process_key_press

        def process_key_press(keycode):
            delta = PAGE_KEYS.get(keycode)
            if delta is not None:
                page(*delta)
                return
            original(keycode)

        popup.popup.win.process_key_press = process_key_press

    def show(self):
        """Build the clock-click callback. Toggle behaviour: if a popup
        from a previous call is still open, closes it instead of opening
        a second one (mirrors LayoutHelpPopup.show()).

        TEMPORARY: click-outside/focus-change and Escape are disabled
        below so the popup only closes via a clock re-click, to hold it
        open for screenshots while the design is finalized."""

        def _open(qtile, month=None, year=None) -> None:
            old_popup = self._popup

            popup = self._build_popup(
                qtile, month=month, year=year,
                on_navigate=lambda new_month, new_year: _open(qtile, new_month, new_year),
            )
            self._popup = popup
            popup.show(x=self.x_offset, y=self.y_offset, relative_to=3, relative_to_bar=False)
            self._wrap_key_press(popup, popup._page)
            # PopupGridLayout.show() subscribes client_focus/focus_change,
            # which fire on ANY focus change (e.g. focus-follows-mouse) and
            # close the popup. Undo that.
            hook.unsubscribe.client_focus(popup.focus_change)
            hook.unsubscribe.focus_change(popup.focus_change)

            # Kill the old popup (if paging triggered this rebuild) only after
            # the new one is shown, so there's no gap with nothing displayed.
            if old_popup is not None:
                old_popup.kill()

        @lazy.function
        def _show(qtile):
            popup = self._popup
            if popup is not None and not popup._killed:
                popup.kill()
                self._popup = None
                return

            _open(qtile)

        return _show()
```

- [ ] **Step 2: Replace `qtile/tests/popups/test_calendar.py` in full**

```python
import datetime

from libqtile.backend.x11.xkeysyms import keysyms

from qconfig.popups import calendar as calendar_popup
from qconfig.popups.calendar import CalendarPopup

JULY_2026 = (
    '      July 2026     \n'
    'Su Mo Tu We Th Fr Sa\n'
    '          1  2  3  4\n'
    ' 5  6  7  8  9 10 11\n'
    '12 13 14 15 16 17 18\n'
    '19 20 21 22 23 24 25\n'
    '26 27 28 29 30 31   \n'
    '                    \n'
)


def test_title_uses_month_color():
    popup = CalendarPopup()
    title = popup.format_month_title(7, 2026)
    assert f'<span foreground="{popup.month_color}">' in title
    assert 'Jul 2026' in title


def test_title_uses_short_month_names():
    popup = CalendarPopup()
    title = popup.format_month_title(1, 2027)
    assert 'Jan 2027' in title


def test_today_is_highlighted_when_viewing_current_month():
    popup = CalendarPopup()
    grid = popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 7, 15), cal_output=JULY_2026,
    )
    assert f'<span foreground="{popup.today_color}">15 </span>' in grid


def test_no_day_highlighted_when_viewing_a_different_month():
    popup = CalendarPopup()
    grid = popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 8, 15), cal_output=JULY_2026,
    )
    assert f'<b><span foreground="{popup.today_color}">' not in grid


def test_weekend_columns_use_weekend_color():
    popup = CalendarPopup()
    grid = popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 7, 1), cal_output=JULY_2026,
    )
    # July 4, 2026 is a Saturday -- the rightmost (weekend) column of its row
    assert f'<span foreground="{popup.weekend_color}"> 4</span>' in grid


def test_weekday_header_cells_use_weekday_color():
    popup = CalendarPopup()
    grid = popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 7, 1), cal_output=JULY_2026,
    )
    # "Mo" is a weekday header cell
    assert f'<span foreground="{popup.weekday_color}"><b>Mo </b></span>' in grid


def test_grid_defaults_to_current_month_and_real_cal_when_not_supplied():
    # No injected args: exercises the real datetime.date.today() and subprocess
    # ['cal', ...] path. Just confirm it runs and returns non-empty markup,
    # without asserting exact day layout (which is date-dependent by design).
    grid = CalendarPopup().format_calendar_grid()
    assert '<span font_desc="monospace">' in grid


def test_grid_row_count_counts_header_plus_real_week_rows():
    # July 2026 spans 5 real week rows (Jul 1 2026 is a Wednesday, Jul 31
    # a Friday) -- cal pads the fixture's raw output with 1 blank
    # trailing line to reach its usual 6-week-row-slot height.
    assert calendar_popup.grid_row_count(JULY_2026) == 6


def test_grid_row_count_trims_cals_blank_padding_rows():
    # Feb 2026: Feb 1 is a Sunday, so the month is exactly 4 full weeks --
    # cal pads its raw output with 2 blank trailing lines to reach its
    # usual 6-week-row height. Those shouldn't count.
    feb_2026 = (
        '   February 2026    \n'
        'Su Mo Tu We Th Fr Sa\n'
        ' 1  2  3  4  5  6  7\n'
        ' 8  9 10 11 12 13 14\n'
        '15 16 17 18 19 20 21\n'
        '22 23 24 25 26 27 28\n'
        '                    \n'
        '                    \n'
    )
    assert calendar_popup.grid_row_count(feb_2026) == 5


def test_build_popup_constructs_grid_with_correct_structure():
    """Test that _build_popup creates a PopupGridLayout with expected structure.
    Catches regressions where rows/cols or control count might be accidentally
    changed."""
    popup_config = CalendarPopup()
    popup = popup_config._build_popup(None, month=7, year=2026)
    # July 2026 needs 6 grid rows (header + 5 weeks) plus the title row.
    assert popup.rows == CalendarPopup._TITLE_ROW_SPAN + 6
    assert popup.cols == 7
    assert len(popup.controls) == 7


def test_build_popup_sizes_itself_to_the_requested_months_grid():
    """A short month (fewer week rows) should produce a smaller popup
    than a full 6-week month -- this is the whole point of computing
    rows/height per month instead of using a fixed size."""
    popup_config = CalendarPopup()
    short_popup = popup_config._build_popup(None, month=2, year=2026)  # 4 weeks
    long_popup = popup_config._build_popup(None, month=7, year=2026)  # 5 weeks

    by_name_short = {c.name: c for c in short_popup.controls}
    by_name_long = {c.name: c for c in long_popup.controls}

    assert by_name_short['body'].row_span == 5  # header + 4 weeks
    assert by_name_long['body'].row_span == 6  # header + 5 weeks
    assert by_name_short['title'].row_span == 1
    assert short_popup.height < long_popup.height


def test_build_popup_controls_are_named_for_update_controls():
    """update_controls() targets controls by name -- the title and body
    controls must be individually addressable so paging can redraw them
    without touching the arrow controls."""
    popup = CalendarPopup()._build_popup(None)
    names = {c.name for c in popup.controls}
    assert names == {
        'title_bg', 'prev_year', 'prev_month', 'title', 'next_month', 'next_year', 'body',
    }


def test_build_popup_arrow_controls_have_click_callbacks():
    popup = CalendarPopup()._build_popup(None)
    by_name = {c.name: c for c in popup.controls}
    for name in ('prev_year', 'prev_month', 'next_month', 'next_year'):
        assert 'Button1' in by_name[name].mouse_callbacks

    # markup=True allows HTML span tags for colors to render correctly
    assert by_name['title'].markup is True
    assert by_name['body'].markup is True


def test_build_popup_title_and_body_show_the_requested_month_by_default():
    popup_config = CalendarPopup()
    popup = popup_config._build_popup(None)
    by_name = {c.name: c for c in popup.controls}
    today = datetime.date.today()
    assert popup_config.format_month_title(today.month, today.year) == by_name['title'].text
    assert by_name['body'].text == popup_config.format_calendar_grid(
        today.month, today.year, today=today,
    )


def test_page_steps_forward_one_month():
    targets = []
    popup = CalendarPopup()._build_popup(
        None, month=6, year=2026, on_navigate=lambda m, y: targets.append((m, y)),
    )
    popup._page(delta_months=1)
    assert targets == [(7, 2026)]


def test_page_steps_backward_one_month():
    targets = []
    popup = CalendarPopup()._build_popup(
        None, month=6, year=2026, on_navigate=lambda m, y: targets.append((m, y)),
    )
    popup._page(delta_months=-1)
    assert targets == [(5, 2026)]


def test_page_steps_a_year_and_keeps_the_month():
    targets = []
    popup = CalendarPopup()._build_popup(
        None, month=7, year=2026, on_navigate=lambda m, y: targets.append((m, y)),
    )
    popup._page(delta_years=1)
    assert targets == [(7, 2027)]


def test_page_rolls_over_december_to_january_of_the_next_year():
    targets = []
    popup = CalendarPopup()._build_popup(
        None, month=12, year=2026, on_navigate=lambda m, y: targets.append((m, y)),
    )
    popup._page(delta_months=1)
    assert targets == [(1, 2027)]


def test_page_rolls_under_january_to_december_of_the_previous_year():
    targets = []
    popup = CalendarPopup()._build_popup(
        None, month=1, year=2026, on_navigate=lambda m, y: targets.append((m, y)),
    )
    popup._page(delta_months=-1)
    assert targets == [(12, 2025)]


def test_page_is_a_no_op_without_an_on_navigate_callback():
    # _build_popup(None) with no on_navigate (the common/default case) must
    # not raise just because nothing is listening for the navigation.
    popup = CalendarPopup()._build_popup(None, month=6, year=2026)
    popup._page(delta_months=1)  # should not raise


def test_go_to_today_navigates_to_the_current_month():
    targets = []
    today = datetime.date.today()
    popup = CalendarPopup()._build_popup(
        None, month=1, year=2000, on_navigate=lambda m, y: targets.append((m, y)),
    )
    by_name = {c.name: c for c in popup.controls}

    by_name['title'].mouse_callbacks['Button1']()

    assert targets == [(today.month, today.year)]


def test_page_keys_map_to_expected_deltas():
    assert calendar_popup.PAGE_KEYS[keysyms['comma']] == (-1, 0)
    assert calendar_popup.PAGE_KEYS[keysyms['period']] == (1, 0)
    assert calendar_popup.PAGE_KEYS[keysyms['less']] == (0, -1)
    assert calendar_popup.PAGE_KEYS[keysyms['greater']] == (0, 1)


class _FakeWin:
    def __init__(self):
        self.calls = []

    def process_key_press(self, keycode):
        self.calls.append(keycode)


class _FakePopup:
    def __init__(self):
        self.popup = type('_Inner', (), {})()
        self.popup.win = _FakeWin()


def test_wrap_key_press_pages_on_known_keys_without_calling_original():
    fake_popup = _FakePopup()
    page_calls = []

    CalendarPopup()._wrap_key_press(fake_popup, lambda dm=0, dy=0: page_calls.append((dm, dy)))
    fake_popup.popup.win.process_key_press(keysyms['comma'])

    assert page_calls == [(-1, 0)]
    assert fake_popup.popup.win.calls == []


def test_wrap_key_press_falls_through_to_original_on_unknown_keys():
    fake_popup = _FakePopup()
    original = fake_popup.popup.win.process_key_press

    CalendarPopup()._wrap_key_press(fake_popup, lambda dm=0, dy=0: None)
    fake_popup.popup.win.process_key_press(keysyms['escape'])

    assert original.__self__.calls == [keysyms['escape']]


def test_build_popup_uses_configured_colors_and_labels():
    popup_config = CalendarPopup(
        margin=30, month_color='#123456',
        prev_year_label='[[', next_year_label=']]',
    )
    popup = popup_config._build_popup(None, month=7, year=2026)
    by_name = {c.name: c for c in popup.controls}
    assert by_name['prev_year'].text == '[['
    assert by_name['next_year'].text == ']]'
    assert f'<span foreground="#123456">' in by_name['title'].text


def test_arrow_hover_background_is_derived_from_configured_background():
    popup_config = CalendarPopup(background='#000000')
    assert popup_config.arrow_hover_background == calendar_popup._lighten('#000000')
```

- [ ] **Step 3: Run the tests**

Run: `cd qtile && .venv/bin/pytest tests/popups/test_calendar.py -v`
Expected: 26 tests, all PASS (24 existing + 2 new: `test_build_popup_uses_configured_colors_and_labels`, `test_arrow_hover_background_is_derived_from_configured_background`).

- [ ] **Step 4: Commit**

```bash
git add qtile/qconfig/popups/calendar.py qtile/tests/popups/test_calendar.py
git commit -m "Convert CalendarPopup to a Configurable class"
```

---

### Task 4: Wire the three classes into `config.py`

**Files:**
- Modify: `qtile/config.py:13-22` (import block), and the three call sites at (pre-Task-4 line numbers) `112` (`Widget.clock`'s `mouse_callbacks`), `392` (`mod+slash` key), `393` (`mod+grave` key).

**Interfaces:**
- Consumes: `CalendarPopup` (Task 3), `ScrollingMinimapPopup` (Task 2), `LayoutHelpPopup` (Task 1).

- [ ] **Step 1: Update the import block**

In `qtile/config.py`, change:

```python
from qconfig.popups.calendar import make_show_calendar
from qconfig.helpers.kitty_scaling import rescale_all_screens, spawn_scaled_terminal
from qconfig.popups.layout_help import make_show_layout_help
from qconfig.popups.scrolling_minimap import make_show_minimap
from qconfig.helpers.mouse_screen_focus import start_screen_follows_mouse
from qconfig.helpers.screen_locks import enforce_screen_locks, load_screen_locks, make_lock_rule, toggle_screen_lock
from qconfig.helpers.screens import move_window_to_next_screen, move_window_to_prev_screen
from qconfig.scrolling import Scrolling
from qconfig.helpers.sticky import toggle_sticky_windows
from qconfig.variables import *
```

to:

```python
from qconfig.popups.calendar import CalendarPopup
from qconfig.helpers.kitty_scaling import rescale_all_screens, spawn_scaled_terminal
from qconfig.popups.layout_help import LayoutHelpPopup
from qconfig.popups.scrolling_minimap import ScrollingMinimapPopup
from qconfig.helpers.mouse_screen_focus import start_screen_follows_mouse
from qconfig.helpers.screen_locks import enforce_screen_locks, load_screen_locks, make_lock_rule, toggle_screen_lock
from qconfig.helpers.screens import move_window_to_next_screen, move_window_to_prev_screen
from qconfig.scrolling import Scrolling
from qconfig.helpers.sticky import toggle_sticky_windows
from qconfig.variables import *
```

- [ ] **Step 2: Instantiate the three popups**

Immediately after that import block (before the `# HOOKS & FUNCTIONS` section), add:

```python
#
# POPUPS
#

calendar_popup = CalendarPopup(
    month_color=theme['urgent'], today_color=theme['urgent'],
    weekend_color=theme['accent'], weekday_color=theme['foreground'],
    foreground=theme['foreground'], background=theme['background'],
    alt_background=theme['alt_background'], border=theme['accent'],
)
scrolling_minimap_popup = ScrollingMinimapPopup(
    focused_color=theme['foreground'], row_focus_color=theme['accent'],
    unfocused_color=theme['disabled'], viewport_color=theme['urgent'] + 'af',
    background=theme['background'], border=theme['accent'],
)
layout_help_popup = LayoutHelpPopup(
    foreground=theme['foreground'], background=theme['background'], accent=theme['accent'],
)
```

- [ ] **Step 3: Update the clock widget's click callback**

Find (in the `Widget.clock` dict):

```python
    clock = dict(
        format='%a %d %b %I:%M %p',
        padding=15,
        decorations=[widget.decorations.RectDecoration(**widget_background)],
        mouse_callbacks={
            'Button1': make_show_calendar()()
        },
    )
```

Change to:

```python
    clock = dict(
        format='%a %d %b %I:%M %p',
        padding=15,
        decorations=[widget.decorations.RectDecoration(**widget_background)],
        mouse_callbacks={
            'Button1': calendar_popup.show()
        },
    )
```

- [ ] **Step 4: Update the mod+slash and mod+grave keys**

Find:

```python
# mod+slash: show keybinding help for the active layout
keys.append(Key([mod], 'slash', make_show_layout_help()()))
keys.append(Key([mod], 'grave', make_show_minimap()()))
```

Change to:

```python
# mod+slash: show keybinding help for the active layout
keys.append(Key([mod], 'slash', layout_help_popup.show()))
keys.append(Key([mod], 'grave', scrolling_minimap_popup.show()))
```

- [ ] **Step 5: Verify `config.py` imports cleanly**

Run: `cd qtile && .venv/bin/python3 -c "import config"`
Expected: no output, exit code 0 -- no `ImportError`/`ModuleNotFoundError`/`AttributeError`. (qtile itself will fail to fully initialize outside a real X session -- that's expected and fine; a clean import is the actual bar here.)

- [ ] **Step 6: Run the complete test suite**

Run: `cd qtile && .venv/bin/pytest -v`
Expected: 133 (pre-plan baseline) + 3 (Task 1) + 2 (Task 2) + 2 (Task 3) = 140 tests, all PASS.

- [ ] **Step 7: Commit**

```bash
git add qtile/config.py
git commit -m "Wire CalendarPopup, ScrollingMinimapPopup, and LayoutHelpPopup into config.py"
```
