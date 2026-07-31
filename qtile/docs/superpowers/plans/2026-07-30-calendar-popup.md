# Calendar Popup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the clock widget's click-to-show-calendar behavior (currently a `notify-send` popup via `bin/notify-cal.py`) with a `qtile_extras` popup, matching the existing script's visual output exactly, with month/year parameterized as a seam for future navigation (not implemented now).

**Architecture:** A new module `qtile/calendar_popup.py` — `format_calendar_body(month, year, today, cal_output)` ports the coloring logic from `bin/notify-cal.py` (pulling colors from the real `theme` dict instead of a hardcoded copy), `_build_popup(qtile)` wraps it in a single-`PopupText` `PopupGridLayout` with `markup=True`, and `make_show_calendar()` returns a `@lazy.function` toggle-close callback wired to the clock's `Button1` mouse callback in `config.py`.

**Tech Stack:** Python 3.14, qtile 0.36, `qtile_extras` popup toolkit, pytest via the existing `.venv`.

## Global Constraints

- Visual output matches `bin/notify-cal.py` exactly: same weekend/weekday/today/header coloring, same title formatting. `bin/notify-cal.py` itself is left untouched — do not modify or delete it.
- Colors come from the real `theme` dict (`from variables import theme`), not a separate hardcoded copy.
- `format_calendar_body(month=None, year=None, today=None, cal_output=None)`: `month`/`year` default to the current month/year; `today` defaults to `datetime.date.today()`; `cal_output` defaults to running `cal <month> <year>` via `subprocess`. Today-highlighting only applies when `(month, year) == (today.month, today.year)`.
- Every caller today (`_build_popup`) invokes `format_calendar_body()` with all defaults — always the current month. No navigation UI or keybindings in this plan.
- Dismiss: `Escape`, click-outside, and clicking the clock again while open (toggle-close) — same pattern as `layout_help.py`'s `make_show_layout_help`.
- Position: `popup.show(relative_to=3, relative_to_bar=True)`.
- Run tests with `.venv/bin/pytest test_calendar_popup.py -v` from `/home/derek/dev/dotfiles/qtile`.

---

### Task 1: `format_calendar_body` (coloring logic + tests)

**Files:**
- Create: `qtile/calendar_popup.py`
- Create: `qtile/test_calendar_popup.py`

**Interfaces:**
- Produces: `calendar_popup.format_calendar_body(month: int | None = None, year: int | None = None, today: datetime.date | None = None, cal_output: str | None = None) -> str`.

- [ ] **Step 1: Write the failing tests**

Create `qtile/test_calendar_popup.py`:

```python
import datetime

import calendar_popup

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
    body = calendar_popup.format_calendar_body(
        month=7, year=2026, today=datetime.date(2026, 7, 15), cal_output=JULY_2026,
    )
    assert f'<span foreground="{calendar_popup.MONTH_COLOR}">' in body
    assert 'July 2026' in body


def test_today_is_highlighted_when_viewing_current_month():
    body = calendar_popup.format_calendar_body(
        month=7, year=2026, today=datetime.date(2026, 7, 15), cal_output=JULY_2026,
    )
    assert f'<span foreground="{calendar_popup.TODAY_COLOR}">15</span>' in body


def test_no_day_highlighted_when_viewing_a_different_month():
    body = calendar_popup.format_calendar_body(
        month=7, year=2026, today=datetime.date(2026, 8, 15), cal_output=JULY_2026,
    )
    assert calendar_popup.TODAY_COLOR not in body


def test_weekend_columns_use_weekend_color():
    body = calendar_popup.format_calendar_body(
        month=7, year=2026, today=datetime.date(2026, 7, 1), cal_output=JULY_2026,
    )
    # July 4, 2026 is a Saturday -- the rightmost (weekend) column of its row
    assert f'<span foreground="{calendar_popup.WEEKEND_COLOR}"> 4</span>' in body


def test_weekday_header_cells_use_weekday_color():
    body = calendar_popup.format_calendar_body(
        month=7, year=2026, today=datetime.date(2026, 7, 1), cal_output=JULY_2026,
    )
    # "Mo" is a weekday header cell
    assert f'<span foreground="{calendar_popup.WEEKDAY_COLOR}"><b>Mo </b></span>' in body


def test_defaults_to_current_month_and_real_cal_when_not_supplied():
    # No injected args: exercises the real datetime.date.today() and subprocess
    # ['cal', ...] path. Just confirm it runs and returns non-empty markup
    # containing the current year, without asserting exact day layout (which
    # is date-dependent by design).
    body = calendar_popup.format_calendar_body()
    assert str(datetime.date.today().year) in body
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/derek/dev/dotfiles/qtile
.venv/bin/pytest test_calendar_popup.py -v
```

Expected: collection error (`ModuleNotFoundError: No module named 'calendar_popup'`), since `calendar_popup.py` doesn't exist yet.

- [ ] **Step 3: Implement `format_calendar_body`**

Create `qtile/calendar_popup.py`:

```python
from __future__ import annotations

import datetime
import subprocess

from variables import theme

MONTH_COLOR = theme['urgent']
TODAY_COLOR = theme['urgent']
WEEKEND_COLOR = theme['accent']
WEEKDAY_COLOR = theme['foreground']

MONO_FONT = 'monospace'


def _format_line(line: str, is_header: bool, highlight_day: int | None) -> str:
    line = line.rstrip('\n').ljust(20)
    cells = [line[i * 3:(i + 1) * 3] for i in range(7)]
    out = []

    for col, cell in enumerate(cells):
        is_weekend = col in (0, 6)
        color = WEEKEND_COLOR if is_weekend else WEEKDAY_COLOR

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
                out.append(f'<b><span foreground="{TODAY_COLOR}">{cell}</span></b>')
            else:
                out.append(f'<span foreground="{color}">{cell}</span>')
        else:
            out.append(cell)

    return ''.join(out).rstrip()


def format_calendar_body(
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

    title, lines = lines[0].strip(), lines[1:]

    is_current_month = (month, year) == (today.month, today.year)
    highlight_day = today.day if is_current_month else None

    body = '\n'.join(
        _format_line(line, is_header=(i == 0), highlight_day=highlight_day)
        for i, line in enumerate(lines)
    )
    body = f'<span font_desc="{MONO_FONT}">{body}</span>'
    title = f'<span foreground="{MONTH_COLOR}"><big><b>{title}</b></big></span>'

    return f'{title}\n\n{body}'
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest test_calendar_popup.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add qtile/calendar_popup.py qtile/test_calendar_popup.py
git commit -m "Add calendar coloring logic for calendar popup"
```

---

### Task 2: Popup construction, trigger, and config.py wiring

**Files:**
- Modify: `qtile/calendar_popup.py` (add `_build_popup`, `make_show_calendar`, after `format_calendar_body`)
- Modify: `qtile/config.py` (import, replace the clock's `Button1` callback)

**Interfaces:**
- Consumes: `calendar_popup.format_calendar_body()` from Task 1.
- Produces: `calendar_popup.make_show_calendar()` — returns a `@lazy.function`-decorated callable, used directly as a widget `mouse_callbacks` value (called with zero extra args, e.g. `make_show_calendar()()`, matching the `adjust_brightness`/`make_show_layout_help` pattern already used in `config.py`).

No new automated tests in this task — rendering a real `Popup` requires a live qtile core, same as `layout_help.py`'s popup half. Verified via a Python import-check plus manual Xephyr verification (best-effort, per the same caveat noted in the original layout-help popup work — interactive keypress/click simulation tooling wasn't available in that environment).

- [ ] **Step 1: Add popup-building and trigger logic to `calendar_popup.py`**

Add these two imports to the TOP of `qtile/calendar_popup.py`, immediately after `import subprocess`:

```python
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText
```

Then append to the bottom of `qtile/calendar_popup.py`, after `format_calendar_body`:

```python
POPUP_WIDTH = 260
POPUP_HEIGHT = 260
MARGIN = 10


def _build_popup(qtile) -> PopupGridLayout:
    text = format_calendar_body()

    return PopupGridLayout(
        qtile,
        rows=1,
        cols=1,
        width=POPUP_WIDTH,
        height=POPUP_HEIGHT,
        margin=MARGIN,
        background=theme['background'],
        border=theme['accent'],
        border_width=2,
        controls=[
            PopupText(
                text=text,
                markup=True,
                row=0, col=0,
                h_align='center',
                v_align='top',
                fontsize=12,
                foreground=theme['foreground'],
                # Force this control focusable so the popup grabs keyboard
                # focus (PopupGridLayout only wires up Escape/keyboard
                # handling when it has at least one focusable control)
                # while keeping the focus highlight invisible against the
                # popup's own background.
                can_focus=True,
                highlight=theme['background'],
            ),
        ],
    )


def make_show_calendar():
    """Build the clock-click callback. Toggle behaviour: if a popup from a
    previous call is still open, closes it instead of opening a second
    one (mirrors layout_help.make_show_layout_help)."""
    state: dict[str, PopupGridLayout | None] = {'popup': None}

    @lazy.function
    def show_calendar(qtile):
        popup = state['popup']
        if popup is not None and not popup._killed:
            popup.kill()
            state['popup'] = None
            return

        popup = _build_popup(qtile)
        state['popup'] = popup
        popup.show(relative_to=3, relative_to_bar=True)

    return show_calendar
```

- [ ] **Step 2: Wire into `config.py`**

Add the import near the other local module imports (alphabetically, before `from kitty_scaling import ...`):

```python
from calendar_popup import make_show_calendar
```

Then change the `Widget.clock` dict's `mouse_callbacks` from:

```python
        mouse_callbacks={
            'Button1': lambda: os.system('notify-cal.py')
        },
```

to:

```python
        mouse_callbacks={
            'Button1': make_show_calendar()()
        },
```

- [ ] **Step 3: Verify the config imports cleanly**

```bash
cd /home/derek/dev/dotfiles/qtile
.venv/bin/python -c "
import sys
sys.path.insert(0, '.')
import config
print('OK')
"
```

Expected: prints `OK`, no traceback.

- [ ] **Step 4: Manual verification in Xephyr (best-effort)**

```bash
cd /home/derek/dev/dotfiles/qtile
Xephyr -screen 1280x800 :1 &
DISPLAY=:1 .venv/bin/python -m libqtile start -c config.py &
```

With focus on the Xephyr window, click the clock widget in the bar (top-right):
- A popup should appear near the top-right, just below the bar, showing the current month colorized (weekends, today, header) matching what `bin/notify-cal.py`'s notification used to show.
- Click the clock again — popup closes (toggle), instead of a second popup appearing.
- Reopen, then press `Escape` — popup closes.
- Reopen, then click outside the popup — it closes.

If this environment has no working X display, or no tooling to simulate clicks (this was the case for part of the original layout-help popup work), that's expected — don't block on it; note in the report what was attempted and rely on the import-check plus careful visual review of the diff as primary verification instead.

Kill the Xephyr/qtile processes when done (`kill %1 %2` or close the Xephyr window).

- [ ] **Step 5: Commit**

```bash
git add qtile/calendar_popup.py qtile/config.py
git commit -m "Add calendar popup and wire it to the clock widget's click callback"
```
