# Layout Help Popup Categories Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Group the bindings shown in the `mod+slash` layout keybind help popup into labeled categories (Focus / Move / Reorder / Resize / Structure / Other) instead of one flat list.

**Architecture:** A small `command_name -> category` dict plus a `_group_by_category` helper in `layout_help.py`; `_build_popup` is rewritten to render a category header row before each non-empty category's bindings, replacing its current flat enumeration.

**Tech Stack:** Python 3.14, qtile 0.36, `qtile_extras` popup toolkit, pytest via the existing `.venv`.

## Global Constraints

- `CATEGORY_ORDER = ['Focus', 'Move / Reorder', 'Resize', 'Structure', 'Other']` is the fixed display order; only categories with at least one binding for the active layout are rendered.
- Within a category, bindings keep their original scan order (order in `keys`), not alphabetical.
- Any command name not in `COMMAND_CATEGORIES` falls into `'Other'` via `.get(name, 'Other')` — never silently dropped.
- Category header rows render as `category.upper()` text, styled with `foreground=theme['accent']`, `fontsize=11`, `h_align='left'` — visually distinct from binding rows (`fontsize=12`, `theme['foreground']`, `font='monospace'`).
- The whole-layout "No layout-specific bindings." fallback (already implemented) is unaffected — it fires only when `bindings` is empty overall, not per-category.
- Run tests with `.venv/bin/pytest test_layout_help.py -v` from `/home/derek/dev/dotfiles/qtile`.

---

### Task 1: Category grouping in `_build_popup`

**Files:**
- Modify: `qtile/layout_help.py` (replace the body of `_build_popup`, add `COMMAND_CATEGORIES`, `CATEGORY_ORDER`, `_group_by_category` above it)
- Modify: `qtile/test_layout_help.py` (update `test_build_popup_row_count_for_populated_bindings`, add 3 new tests)

**Interfaces:**
- Consumes: `_build_popup(qtile, layout, bindings)` from the existing popup work — same signature, same callers (`make_show_layout_help`'s `show_layout_help` closure), unchanged.
- Produces: `layout_help.COMMAND_CATEGORIES: dict[str, str]`, `layout_help.CATEGORY_ORDER: list[str]`, `layout_help._group_by_category(bindings: list[tuple[str, str]]) -> list[tuple[str, list[tuple[str, str]]]]` (list of `(category, items)` pairs, `CATEGORY_ORDER`-ordered, empty categories omitted).

The current `qtile/layout_help.py` (for exact context — do not guess at surrounding code):

```python
from __future__ import annotations

from libqtile.config import Key
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText

from variables import theme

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


ROW_HEIGHT = 26
MARGIN = 10
POPUP_WIDTH = 420


def _build_popup(qtile, layout, bindings: list[tuple[str, str]]) -> PopupGridLayout:
    title = type(layout).__name__
    rows = 1 + max(len(bindings), 1)

    controls = [
        PopupText(
            text=title,
            row=0, col=0,
            h_align='center',
            fontsize=14,
            foreground=theme['foreground'],
            # Force this control focusable so the popup grabs keyboard focus
            # (PopupGridLayout only wires up Escape/keyboard handling when it
            # has at least one focusable control) while keeping the focus
            # highlight invisible against the popup's own background.
            can_focus=True,
            highlight=theme['background'],
        ),
    ]

    if bindings:
        for i, (combo, name) in enumerate(bindings, start=1):
            controls.append(
                PopupText(
                    text=f'{combo:<20}{name}',
                    row=i, col=0,
                    h_align='left',
                    fontsize=12,
                    font='monospace',
                    foreground=theme['foreground'],
                )
            )
    else:
        controls.append(
            PopupText(
                text='No layout-specific bindings.',
                row=1, col=0,
                h_align='center',
                fontsize=12,
                foreground=theme['foreground'],
            )
        )

    return PopupGridLayout(
        qtile,
        rows=rows,
        cols=1,
        width=POPUP_WIDTH,
        height=rows * ROW_HEIGHT + 2 * MARGIN,
        margin=MARGIN,
        background=theme['background'],
        border=theme['accent'],
        border_width=2,
        controls=controls,
    )


def make_show_layout_help(keys: list[Key]):
    """Build the mod+slash callback. Scans `keys` once (cached in this
    closure) and, on each call, filters by the active layout's supported
    commands, builds a fresh popup, and shows it -- or, if a popup from a
    previous call is still open, closes it instead (toggle behaviour)."""
    cache: dict[str, list[tuple[str, str]]] = {}
    state: dict[str, PopupGridLayout | None] = {'popup': None}

    def _pairs() -> list[tuple[str, str]]:
        if 'pairs' not in cache:
            cache['pairs'] = scan_layout_keys(keys)
        return cache['pairs']

    @lazy.function
    def show_layout_help(qtile):
        popup = state['popup']
        if popup is not None and not popup._killed:
            popup.kill()
            state['popup'] = None
            return

        layout = qtile.current_screen.group.layout
        supported = set(layout.commands())
        bindings = [(combo, name) for combo, name in _pairs() if name in supported]

        popup = _build_popup(qtile, layout, bindings)
        state['popup'] = popup
        popup.show(centered=True)

    return show_layout_help
```

- [ ] **Step 1: Write the failing tests**

The current `qtile/test_layout_help.py` ends with these three tests (for exact context):

```python
def test_build_popup_title_is_layout_class_name():
    layout = ScrollingRowsStub([])
    popup = _build_popup(None, layout, [])
    assert popup.controls[0].text == 'ScrollingRowsStub'


def test_build_popup_row_count_for_populated_bindings():
    layout = ScrollingRowsStub(['left', 'right'])
    bindings = [('mod+h', 'left'), ('mod+l', 'right')]
    popup = _build_popup(None, layout, bindings)
    assert popup.rows == len(bindings) + 1


def test_build_popup_empty_state_fallback():
    layout = ScrollingRowsStub([])
    popup = _build_popup(None, layout, [])
    assert popup.rows == 2
    assert popup.controls[1].text == 'No layout-specific bindings.'
```

Replace `test_build_popup_row_count_for_populated_bindings` (its assertion is
about to become wrong — both `left` and `right` are in the `Focus` category,
so the popup now has an extra header row) and append three new tests, so the
file's tail becomes:

```python
def test_build_popup_title_is_layout_class_name():
    layout = ScrollingRowsStub([])
    popup = _build_popup(None, layout, [])
    assert popup.controls[0].text == 'ScrollingRowsStub'


def test_build_popup_row_count_for_populated_bindings():
    layout = ScrollingRowsStub(['left', 'right'])
    bindings = [('mod+h', 'left'), ('mod+l', 'right')]
    popup = _build_popup(None, layout, bindings)
    # title + one "Focus" category header + 2 bindings
    assert popup.rows == 4


def test_build_popup_empty_state_fallback():
    layout = ScrollingRowsStub([])
    popup = _build_popup(None, layout, [])
    assert popup.rows == 2
    assert popup.controls[1].text == 'No layout-specific bindings.'


def test_build_popup_groups_bindings_by_category():
    layout = ScrollingRowsStub(['left', 'shuffle_left', 'grow_width'])
    bindings = [
        ('mod+shift+h', 'shuffle_left'),
        ('mod+equal', 'grow_width'),
        ('mod+h', 'left'),
    ]
    popup = _build_popup(None, layout, bindings)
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
    popup = _build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == ['ScrollingRowsStub', 'RESIZE', f'{"mod+equal":<20}grow_width']
    assert 'FOCUS' not in texts
    assert 'MOVE / REORDER' not in texts


def test_build_popup_unmapped_command_falls_to_other():
    layout = ScrollingRowsStub(['some_future_command'])
    bindings = [('mod+z', 'some_future_command')]
    popup = _build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == ['ScrollingRowsStub', 'OTHER', f'{"mod+z":<20}some_future_command']
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/derek/dev/dotfiles/qtile
.venv/bin/pytest test_layout_help.py -v
```

Expected: `test_build_popup_row_count_for_populated_bindings` FAILs (asserts
`popup.rows == 4` against the current code's `3`), and the three new tests
FAIL with `AttributeError` or assertion mismatches (category headers don't
exist yet). The 6 pre-existing scan/format/title/empty-state tests still
PASS (unaffected by this change).

- [ ] **Step 3: Implement category grouping**

In `qtile/layout_help.py`, insert this block immediately before `ROW_HEIGHT = 26`:

```python
COMMAND_CATEGORIES: dict[str, str] = {
    'left': 'Focus',
    'right': 'Focus',
    'up': 'Focus',
    'down': 'Focus',
    'next': 'Focus',
    'previous': 'Focus',

    'shuffle_left': 'Move / Reorder',
    'shuffle_right': 'Move / Reorder',
    'shuffle_up': 'Move / Reorder',
    'shuffle_down': 'Move / Reorder',
    'move_up': 'Move / Reorder',
    'move_down': 'Move / Reorder',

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
        groups[category].append((combo, name))
    return [(cat, items) for cat, items in groups.items() if items]
```

Then replace the entire body of `_build_popup` with:

```python
def _build_popup(qtile, layout, bindings: list[tuple[str, str]]) -> PopupGridLayout:
    title = type(layout).__name__
    grouped = _group_by_category(bindings)

    controls = [
        PopupText(
            text=title,
            row=0, col=0,
            h_align='center',
            fontsize=14,
            foreground=theme['foreground'],
            # Force this control focusable so the popup grabs keyboard focus
            # (PopupGridLayout only wires up Escape/keyboard handling when it
            # has at least one focusable control) while keeping the focus
            # highlight invisible against the popup's own background.
            can_focus=True,
            highlight=theme['background'],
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
                    foreground=theme['accent'],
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
                        foreground=theme['foreground'],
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
                foreground=theme['foreground'],
            )
        )
        row += 1

    rows = row

    return PopupGridLayout(
        qtile,
        rows=rows,
        cols=1,
        width=POPUP_WIDTH,
        height=rows * ROW_HEIGHT + 2 * MARGIN,
        margin=MARGIN,
        background=theme['background'],
        border=theme['accent'],
        border_width=2,
        controls=controls,
    )
```

Everything else in `qtile/layout_help.py` (`MOD_DISPLAY`, `format_key_combo`,
`scan_layout_keys`, `ROW_HEIGHT`/`MARGIN`/`POPUP_WIDTH`, `make_show_layout_help`)
is unchanged.

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_layout_help.py -v
```

Expected: all 12 tests PASS (6 pre-existing scan/format tests + updated
`test_build_popup_row_count_for_populated_bindings` + `test_build_popup_title_is_layout_class_name`
+ `test_build_popup_empty_state_fallback` + 3 new category tests).

- [ ] **Step 5: Manual spot-check (best-effort)**

```bash
cd /home/derek/dev/dotfiles/qtile
.venv/bin/python -c "
import sys
sys.path.insert(0, '.')
import config
print('keys:', len(config.keys))
print('OK')
"
```

Expected: prints the key count and `OK`, no traceback (confirms `config.py`
still imports cleanly — this task doesn't touch `config.py`, but the import
check is a cheap sanity check that nothing in `layout_help.py` broke at
module-load time).

If a working Xephyr/X display is available in this environment (it was for
part of the original popup work but tooling to simulate keypresses was not),
optionally boot qtile in a nested Xephyr session and press `mod+slash` while
`ScrollingRows` is active to visually confirm the popup now shows `FOCUS`,
`MOVE / REORDER`, and `RESIZE` as separate accent-colored header rows above
their respective bindings, rather than one flat list. Not blocking if
interactive testing isn't possible in this environment — the unit tests are
the primary verification for this task.

- [ ] **Step 6: Commit**

```bash
git add qtile/layout_help.py qtile/test_layout_help.py
git commit -m "Group layout help popup bindings into categories"
```
