# Layout Keybind Help Popup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `mod+slash` keybinding that opens a small `qtile_extras` popup listing the keybindings relevant to whichever qtile layout is currently active, derived automatically from the existing `keys` list rather than a hand-maintained table.

**Architecture:** A new module `qtile/layout_help.py` scans `config.py`'s `keys` list once for `Key`s whose `lazy.layout.X()` calls target "the current layout" (identified via `LazyCall._call.selectors == [('layout', None)]`), caches the resulting `(key_combo, command_name)` pairs, and at popup-open time filters them down to whichever the active layout's `.commands()` actually supports. A `qtile_extras.popup.toolkit.PopupGridLayout` renders the filtered list, styled from the existing `theme` dict.

**Tech Stack:** Python 3.14, qtile 0.36, `qtile_extras`' popup toolkit (`qtile_extras.popup.toolkit.PopupGridLayout`/`PopupText`), pytest via the existing `.venv`.

## Global Constraints

- Trigger key: `mod+slash`. Dismiss: `Escape`, click-outside (both free via `PopupGridLayout` defaults), and pressing `mod+slash` again while open (toggle-close).
- No hand-maintained `{layout_name: [...]}` table — bindings are derived by scanning `keys` and filtering by `layout.commands()`.
- Command labels are raw command names (e.g. `grow_width`), not a separate friendly-text mapping.
- Popup is centered on the current screen, styled from the existing `theme` dict (`variables.py`'s `from themes import cyberpunk as theme`) — no new hardcoded colors.
- If the active layout has zero layout-targeted keys, show the title plus a single "No layout-specific bindings." row rather than an empty grid.
- The `PopupGridLayout` scan cache lives in a closure created once by `make_show_layout_help(keys)`, called from `config.py` after the `keys` list is fully finalized (including per-group hotkeys).

---

### Task 1: Scan/format helpers (`layout_help.py` core logic + tests)

**Files:**
- Create: `qtile/layout_help.py`
- Create: `qtile/test_layout_help.py`

**Interfaces:**
- Produces: `layout_help.format_key_combo(modifiers: list[str], key: str) -> str`
- Produces: `layout_help.scan_layout_keys(keys: list[Key]) -> list[tuple[str, str]]` — each tuple is `(human_key_combo, command_name)`.

- [ ] **Step 1: Write the failing tests**

Create `qtile/test_layout_help.py`:

```python
from libqtile.config import Key
from libqtile.lazy import lazy

import layout_help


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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/derek/dev/dotfiles/qtile
.venv/bin/pytest test_layout_help.py -v
```

Expected: collection error (`ModuleNotFoundError: No module named 'layout_help'`), since `layout_help.py` doesn't exist yet.

- [ ] **Step 3: Implement the helpers**

Create `qtile/layout_help.py`:

```python
from __future__ import annotations

from libqtile.config import Key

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
            call = cmd._call
            if call.selectors == [('layout', None)]:
                pairs.append((combo, call.name))
    return pairs
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_layout_help.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add qtile/layout_help.py qtile/test_layout_help.py
git commit -m "Add key-scanning helpers for layout keybind help popup"
```

---

### Task 2: Popup construction, trigger/toggle, and config.py wiring

**Files:**
- Modify: `qtile/layout_help.py` (add popup-building + trigger function, after `scan_layout_keys`)
- Modify: `qtile/config.py` (import, append the new key after the groups loop)

**Interfaces:**
- Consumes: `layout_help.format_key_combo`, `layout_help.scan_layout_keys` from Task 1.
- Produces: `layout_help.make_show_layout_help(keys: list[Key])` — returns a `@lazy.function`-decorated callable, used exactly like the existing `adjust_brightness` pattern in `config.py` (called with the extra args it needs — here zero — inside `Key(...)`, e.g. `make_show_layout_help(keys)()`).

No new automated tests in this task — rendering a real `Popup` requires a live qtile core (`_configure(qtile)` needs a real drawer), so this task is verified via a Python import-check plus manual Xephyr verification, the same approach used for wiring `ScrollingRows` into `config.py`.

- [ ] **Step 1: Add popup-building and trigger logic to `layout_help.py`**

First, add these three import lines to the TOP of `qtile/layout_help.py`, immediately after the existing `from libqtile.config import Key` line (Python imports belong at the top of the file, not inline mid-file):

```python
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText

from variables import theme
```

Then append the rest of this to the bottom of `qtile/layout_help.py`, after `scan_layout_keys`:

```python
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

- [ ] **Step 2: Wire into `config.py`**

Add the import near the other local module imports (alphabetically, after `from kitty_scaling import ...` and before `from mouse_screen_focus import ...`):

```python
from layout_help import make_show_layout_help
```

Then, after the groups loop (which appends per-group hotkeys to `keys`) — find the block:

```python
groups = []
for idx, (label, config) in enumerate(group_setup):
    hotkey = str(idx + 1)
    config.setdefault('layout', 'tile')
    groups.append(Group(label, **config))

    # mod + hotkey = switch to group
    keys.append(Key([mod], hotkey, lazy.group[label].toscreen()))

    # mod + shift + hotkey = move focused window to group
    keys.append(Key([mod, 'shift'], hotkey, lazy.window.togroup(label)))
```

and add immediately after it:

```python
# mod+slash: show keybinding help for the active layout
keys.append(Key([mod], 'slash', make_show_layout_help(keys)()))
```

- [ ] **Step 3: Verify the config imports cleanly**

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

Expected: prints the key count and `OK`, no traceback.

- [ ] **Step 4: Manual verification in Xephyr**

```bash
cd /home/derek/dev/dotfiles/qtile
Xephyr -screen 1280x800 :1 &
DISPLAY=:1 .venv/bin/python -m libqtile start -c config.py &
```

With focus on the Xephyr window:
- Press `mod+slash` — a popup should appear, centered, showing the active layout's class name as a title and its layout-targeted keybindings below (e.g. `ScrollingRows` shows `mod+h  left`, `mod+j  down`, etc.).
- Press `Escape` — popup closes.
- Press `mod+slash` again to reopen, then press `mod+slash` a second time — popup closes (toggle), instead of a second popup appearing.
- Press `mod+slash` to reopen, then click outside the popup — it closes.
- Switch layouts (`mod+Up`/`mod+Down`) and press `mod+slash` again — the popup's title and bindings should change to match the newly active layout (e.g. switching to `Tile` shows Tile's `shuffle_left`/`shuffle_right`/`increase_ratio`/etc., not ScrollingRows' bindings).

Kill the Xephyr/qtile processes when done (`kill %1 %2` or close the Xephyr window).

- [ ] **Step 5: Commit**

```bash
git add qtile/layout_help.py qtile/config.py
git commit -m "Add mod+slash layout keybind help popup"
```
