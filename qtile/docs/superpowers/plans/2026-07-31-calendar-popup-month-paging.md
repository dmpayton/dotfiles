# Calendar Popup Month Paging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add clickable prev/next arrow controls and comma/period/less/greater keybindings to `qtile/calendar_popup.py` so the calendar popup can page between months and years instead of always showing the current month.

**Architecture:** Split the existing `format_calendar_body` into `format_month_title` (just the colored month/year header) and `format_calendar_grid` (just the colored day grid), so they can be redrawn independently. Restructure `_build_popup` into a 2-row `PopupGridLayout`: row 0 has four arrow controls flanking a named `title` control, row 1 has a named `body` control. A `_page(delta_months, delta_years)` closure inside `_build_popup` tracks the currently-displayed month/year and redraws via `popup.update_controls(title=..., body=...)`. Arrow controls call `_page` via their `Button1` mouse callback. After `popup.show()`, `make_show_calendar` wraps the popup's own key handler so `comma`/`period`/`less`/`greater` also call `_page`, falling through to the original handler for every other key.

**Tech Stack:** Python 3.14, `qtile_extras.popup.toolkit` (`PopupGridLayout`, `PopupText`), `libqtile.backend.x11.xkeysyms.keysyms`, pytest via the project's `.venv` (`uv venv --system-site-packages .venv --python 3.14`).

## Global Constraints

- Colors come from the live `theme` dict (`from variables import theme`) — never hardcode hex values.
- All popup text uses Pango markup (`markup=True`) via `<span>` tags, matching the existing coloring functions.
- Tests must not require a live X connection — construct with `qtile=None`, following the existing `test_calendar_popup.py` pattern (only `.show()`/`._configure()` touch real X).
- Paging keybindings (`comma`/`period`/`less`/`greater`) must only be intercepted while the popup itself owns X input focus — implemented by wrapping the popup's own `process_key_press` handler, never as global `qtile.config.Key()` bindings (those would swallow the plain characters everywhere, in every window).
- The existing temporary dismiss behavior (Escape disabled via `keymap={'close': []}`, click-outside/focus-change hooks unsubscribed in `make_show_calendar`, popup closes only via clock re-click) is untouched by this plan.
- Reuses the existing `.venv`/pytest setup already present in `qtile/` — no new dependencies.

---

### Task 1: Split `format_calendar_body` into `format_month_title` and `format_calendar_grid`

**Files:**
- Modify: `qtile/calendar_popup.py:51-85` (replace `format_calendar_body`)
- Test: `qtile/test_calendar_popup.py` (replace the 6 existing `format_calendar_body` tests)

**Interfaces:**
- Produces: `format_month_title(month: int, year: int) -> str` — returns just the colored title span (e.g. `<span foreground="...">...July 2026...</span>`), reading `cal`'s own header line via `subprocess.check_output(['cal', str(month), str(year)])`.
- Produces: `format_calendar_grid(month: int | None = None, year: int | None = None, today: datetime.date | None = None, cal_output: str | None = None) -> str` — same defaulting/coloring logic `format_calendar_body` had, minus the title line.
- Removes: `format_calendar_body` (no remaining callers after Task 2 lands; this task updates the two failing tests that used it and Task 2 removes the module's own remaining call site — see Task 2 Interfaces).

- [ ] **Step 1: Write the failing tests for the two new functions**

Replace the whole contents of `qtile/test_calendar_popup.py` with:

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
    title = calendar_popup.format_month_title(7, 2026)
    assert f'<span foreground="{calendar_popup.MONTH_COLOR}">' in title
    assert 'July 2026' in title


def test_title_reflects_the_requested_month_and_year():
    title = calendar_popup.format_month_title(1, 2027)
    assert 'January 2027' in title


def test_today_is_highlighted_when_viewing_current_month():
    grid = calendar_popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 7, 15), cal_output=JULY_2026,
    )
    assert f'<span foreground="{calendar_popup.TODAY_COLOR}">15 </span>' in grid


def test_no_day_highlighted_when_viewing_a_different_month():
    grid = calendar_popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 8, 15), cal_output=JULY_2026,
    )
    assert f'<b><span foreground="{calendar_popup.TODAY_COLOR}">' not in grid


def test_weekend_columns_use_weekend_color():
    grid = calendar_popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 7, 1), cal_output=JULY_2026,
    )
    # July 4, 2026 is a Saturday -- the rightmost (weekend) column of its row
    assert f'<span foreground="{calendar_popup.WEEKEND_COLOR}"> 4</span>' in grid


def test_weekday_header_cells_use_weekday_color():
    grid = calendar_popup.format_calendar_grid(
        month=7, year=2026, today=datetime.date(2026, 7, 1), cal_output=JULY_2026,
    )
    # "Mo" is a weekday header cell
    assert f'<span foreground="{calendar_popup.WEEKDAY_COLOR}"><b>Mo </b></span>' in grid


def test_grid_defaults_to_current_month_and_real_cal_when_not_supplied():
    # No injected args: exercises the real datetime.date.today() and subprocess
    # ['cal', ...] path. Just confirm it runs and returns non-empty markup,
    # without asserting exact day layout (which is date-dependent by design).
    grid = calendar_popup.format_calendar_grid()
    assert '<span font_desc="monospace">' in grid
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_calendar_popup.py -v`
Expected: FAIL — `AttributeError: module 'calendar_popup' has no attribute 'format_month_title'` (and `format_calendar_grid`).

- [ ] **Step 3: Replace `format_calendar_body` with the two split functions**

In `qtile/calendar_popup.py`, replace the `format_calendar_body` function (lines 51-85) with:

```python
def format_month_title(month: int, year: int) -> str:
    cal_output = subprocess.check_output(
        ['cal', str(month), str(year)], text=True,
    )
    lines = cal_output.splitlines()
    title = lines[0].strip() if lines else ''
    return f'<span foreground="{MONTH_COLOR}"><big><b>{title}</b></big></span>'


def format_calendar_grid(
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

    lines = lines[1:]

    is_current_month = (month, year) == (today.month, today.year)
    highlight_day = today.day if is_current_month else None

    grid = '\n'.join(
        _format_line(line, is_header=(i == 0), highlight_day=highlight_day)
        for i, line in enumerate(lines)
    )
    return f'<span font_desc="{MONO_FONT}">{grid}</span>'
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_calendar_popup.py -v`
Expected: The 7 tests above PASS. The two `_build_popup` tests below them (`test_build_popup_constructs_grid_with_correct_structure`, `test_build_popup_control_has_required_properties`) will now FAIL — they still call the now-removed `format_calendar_body` — this is expected and fixed in Task 2.

- [ ] **Step 5: Commit**

```bash
git add qtile/calendar_popup.py qtile/test_calendar_popup.py
git commit -m "Split format_calendar_body into format_month_title and format_calendar_grid"
```

---

### Task 2: Restructure `_build_popup` with paging arrows and `_page`

**Files:**
- Modify: `qtile/calendar_popup.py:88-129` (the `POPUP_WIDTH`/`POPUP_HEIGHT`/`MARGIN`/`X_OFFSET`/`Y_OFFSET` constants block and `_build_popup`)
- Test: `qtile/test_calendar_popup.py` (replace the two stale `_build_popup` tests)

**Interfaces:**
- Consumes: `format_month_title(month, year)` and `format_calendar_grid(month, year, today=...)` from Task 1.
- Produces: `_build_popup(qtile) -> PopupGridLayout` — same signature as before. The returned popup now has 6 controls (`prev_year`, `prev_month`, `title`, `next_month`, `next_year`, `body` — all named, via the `name=` kwarg) arranged in a 2-row, 7-column grid, and a `_page(delta_months=0, delta_years=0)` callable attached as `popup._page`, which Task 3 wires up to keybindings.

- [ ] **Step 1: Write the failing tests for the new popup structure**

In `qtile/test_calendar_popup.py`, replace `test_build_popup_constructs_grid_with_correct_structure` and `test_build_popup_control_has_required_properties` with:

```python
def test_build_popup_constructs_grid_with_correct_structure():
    """Test that _build_popup creates a PopupGridLayout with expected structure.
    Catches regressions where rows/cols or control count might be accidentally
    changed."""
    popup = calendar_popup._build_popup(None)
    assert popup.rows == 2
    assert popup.cols == 7
    assert len(popup.controls) == 6


def test_build_popup_controls_are_named_for_update_controls():
    """update_controls() targets controls by name -- the title and body
    controls must be individually addressable so paging can redraw them
    without touching the arrow controls."""
    popup = calendar_popup._build_popup(None)
    names = {c.name for c in popup.controls}
    assert names == {
        'prev_year', 'prev_month', 'title', 'next_month', 'next_year', 'body',
    }


def test_build_popup_arrow_controls_have_click_callbacks():
    popup = calendar_popup._build_popup(None)
    by_name = {c.name: c for c in popup.controls}
    for name in ('prev_year', 'prev_month', 'next_month', 'next_year'):
        assert 'Button1' in by_name[name].mouse_callbacks

    # markup=True allows HTML span tags for colors to render correctly
    assert by_name['title'].markup is True
    assert by_name['body'].markup is True


def test_build_popup_title_and_body_show_the_current_month_by_default():
    popup = calendar_popup._build_popup(None)
    by_name = {c.name: c for c in popup.controls}
    today = datetime.date.today()
    assert calendar_popup.format_month_title(today.month, today.year) == by_name['title'].text
    assert str(today.year) in by_name['body'].text


def test_page_updates_title_and_body_controls():
    popup = calendar_popup._build_popup(None)
    by_name = {c.name: c for c in popup.controls}
    today = datetime.date.today()

    popup._page(delta_months=1)

    next_month = today.month + 1 if today.month < 12 else 1
    next_year = today.year if today.month < 12 else today.year + 1
    assert calendar_popup.format_month_title(next_month, next_year) == by_name['title'].text


def test_page_steps_a_year_and_keeps_the_month():
    popup = calendar_popup._build_popup(None)
    by_name = {c.name: c for c in popup.controls}
    today = datetime.date.today()

    popup._page(delta_years=1)

    assert calendar_popup.format_month_title(today.month, today.year + 1) == by_name['title'].text


def test_page_rolls_over_december_to_january_of_the_next_year():
    popup = calendar_popup._build_popup(None)
    by_name = {c.name: c for c in popup.controls}

    # Force a known starting point regardless of the real current date.
    popup._page(delta_months=(12 - datetime.date.today().month) + 12)
    assert 'December' in by_name['title'].text

    popup._page(delta_months=1)
    assert 'January' in by_name['title'].text


def test_page_rolls_under_january_to_december_of_the_previous_year():
    popup = calendar_popup._build_popup(None)
    by_name = {c.name: c for c in popup.controls}

    popup._page(delta_months=(1 - datetime.date.today().month))
    assert 'January' in by_name['title'].text

    popup._page(delta_months=-1)
    assert 'December' in by_name['title'].text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_calendar_popup.py -v`
Expected: FAIL — `assert popup.rows == 2` fails (`_build_popup` still returns the old 1x1 layout), and `popup._page` does not exist.

- [ ] **Step 3: Replace the popup-size constants and `_build_popup`**

In `qtile/calendar_popup.py`, replace the constants block and `_build_popup` (lines 88-129) with:

```python
POPUP_WIDTH = 230
POPUP_HEIGHT = 210
MARGIN = 10
X_OFFSET = -9
Y_OFFSET = 47

ARROW_FONTSIZE = 16
TITLE_FONTSIZE = 16
GRID_FONTSIZE = 16

PREV_YEAR_LABEL = '«'  # «
PREV_MONTH_LABEL = '‹'  # ‹
NEXT_MONTH_LABEL = '›'  # ›
NEXT_YEAR_LABEL = '»'  # »


def _build_popup(qtile) -> PopupGridLayout:
    today = datetime.date.today()
    state = {'month': today.month, 'year': today.year, 'today': today}

    def _page(delta_months: int = 0, delta_years: int = 0) -> None:
        total = (state['year'] * 12 + (state['month'] - 1)) + delta_months + delta_years * 12
        year, month0 = divmod(total, 12)
        state['month'] = month0 + 1
        state['year'] = year
        popup.update_controls(
            title=format_month_title(state['month'], state['year']),
            body=format_calendar_grid(state['month'], state['year'], today=state['today']),
        )

    def _arrow_callback(delta_months: int = 0, delta_years: int = 0):
        return lambda: _page(delta_months=delta_months, delta_years=delta_years)

    def _arrow(text, name, col, callback):
        return PopupText(
            text=text,
            name=name,
            markup=True,
            row=0, col=col,
            h_align='center',
            v_align='top',
            fontsize=ARROW_FONTSIZE,
            foreground=theme['foreground'],
            highlight=theme['background'],
            mouse_callbacks={'Button1': callback},
        )

    popup = PopupGridLayout(
        qtile,
        rows=2,
        cols=7,
        width=POPUP_WIDTH,
        height=POPUP_HEIGHT,
        margin=MARGIN,
        background=theme['background'],
        border=theme['accent'],
        border_width=2,
        # TEMPORARY: disable Escape-to-close so the popup only closes via
        # a clock re-click, to hold it open for screenshots.
        keymap={'close': []},
        controls=[
            _arrow(PREV_YEAR_LABEL, 'prev_year', 0, _arrow_callback(delta_years=-1)),
            _arrow(PREV_MONTH_LABEL, 'prev_month', 1, _arrow_callback(delta_months=-1)),
            PopupText(
                text=format_month_title(state['month'], state['year']),
                name='title',
                markup=True,
                row=0, col=2, col_span=3,
                h_align='center',
                v_align='top',
                fontsize=TITLE_FONTSIZE,
                foreground=theme['foreground'],
                # Force this control focusable so the popup grabs keyboard
                # focus (PopupGridLayout only wires up Escape/keyboard
                # handling when it has at least one focusable control)
                # while keeping the focus highlight invisible against the
                # popup's own background.
                can_focus=True,
                highlight=theme['background'],
            ),
            _arrow(NEXT_MONTH_LABEL, 'next_month', 5, _arrow_callback(delta_months=1)),
            _arrow(NEXT_YEAR_LABEL, 'next_year', 6, _arrow_callback(delta_years=1)),
            PopupText(
                text=format_calendar_grid(state['month'], state['year'], today=state['today']),
                name='body',
                markup=True,
                row=1, col=0, col_span=7,
                h_align='center',
                v_align='top',
                fontsize=GRID_FONTSIZE,
                foreground=theme['foreground'],
                can_focus=True,
                highlight=theme['background'],
            ),
        ],
    )
    popup._page = _page
    return popup
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_calendar_popup.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add qtile/calendar_popup.py qtile/test_calendar_popup.py
git commit -m "Restructure calendar popup with paging arrows and _page"
```

---

### Task 3: Wire comma/period/less/greater keybindings to `_page`

**Files:**
- Modify: `qtile/calendar_popup.py:132-159` (`make_show_calendar`, plus a new module-level `PAGE_KEYS` and `_wrap_key_press` helper)
- Test: `qtile/test_calendar_popup.py` (append new tests)

**Interfaces:**
- Consumes: `popup._page(delta_months=0, delta_years=0)` from Task 2, and `popup.popup.win.process_key_press` (the real popup's key handler, present once `PopupGridLayout._configure()`/`.show()` has run).
- Produces: `PAGE_KEYS: dict[int, tuple[int, int]]` — keysym → `(delta_months, delta_years)`. `_wrap_key_press(popup, page) -> None` — replaces `popup.popup.win.process_key_press` with a wrapper that checks `PAGE_KEYS` first and falls through to the original handler otherwise.

- [ ] **Step 1: Write the failing tests**

Append to `qtile/test_calendar_popup.py`:

```python
from libqtile.backend.x11.xkeysyms import keysyms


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

    calendar_popup._wrap_key_press(fake_popup, lambda dm=0, dy=0: page_calls.append((dm, dy)))
    fake_popup.popup.win.process_key_press(keysyms['comma'])

    assert page_calls == [(-1, 0)]
    assert fake_popup.popup.win.calls == []


def test_wrap_key_press_falls_through_to_original_on_unknown_keys():
    fake_popup = _FakePopup()
    original = fake_popup.popup.win.process_key_press

    calendar_popup._wrap_key_press(fake_popup, lambda dm=0, dy=0: None)
    fake_popup.popup.win.process_key_press(keysyms['Escape'])

    assert original.__self__.calls == [keysyms['Escape']]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd qtile && .venv/bin/pytest test_calendar_popup.py -v`
Expected: FAIL — `AttributeError: module 'calendar_popup' has no attribute 'PAGE_KEYS'` (and `_wrap_key_press`).

- [ ] **Step 3: Add `PAGE_KEYS`, `_wrap_key_press`, and wire them into `make_show_calendar`**

In `qtile/calendar_popup.py`, add this import alongside the existing imports at the top of the file:

```python
from libqtile.backend.x11.xkeysyms import keysyms
```

Add this module-level constant and helper directly above `make_show_calendar`:

```python
PAGE_KEYS = {
    keysyms['comma']: (-1, 0),
    keysyms['period']: (1, 0),
    keysyms['less']: (0, -1),
    keysyms['greater']: (0, 1),
}


def _wrap_key_press(popup, page) -> None:
    """Intercept comma/period/less/greater on the popup's own key handler
    to page months/years, falling through to the original handler (Tab/
    Escape/click-to-select navigation) for every other key. Only affects
    key presses while this popup owns X input focus -- never registered
    as a global qtile Key() binding, so it can't swallow typing anywhere
    else."""
    original = popup.popup.win.process_key_press

    def process_key_press(keycode):
        delta = PAGE_KEYS.get(keycode)
        if delta is not None:
            page(*delta)
            return
        original(keycode)

    popup.popup.win.process_key_press = process_key_press
```

Then update `make_show_calendar`'s `show_calendar` function — add the `_wrap_key_press` call right after `popup.show(...)`:

```python
        popup = _build_popup(qtile)
        state['popup'] = popup
        popup.show(x=X_OFFSET, y=Y_OFFSET, relative_to=3, relative_to_bar=False)
        _wrap_key_press(popup, popup._page)
        # PopupGridLayout.show() subscribes client_focus/focus_change,
        # which fire on ANY focus change (e.g. focus-follows-mouse from
        # mouse_screen_focus.py) and close the popup. Undo that.
        hook.unsubscribe.client_focus(popup.focus_change)
        hook.unsubscribe.focus_change(popup.focus_change)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd qtile && .venv/bin/pytest test_calendar_popup.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Run the full qtile test suite to check for regressions**

Run: `cd qtile && .venv/bin/pytest test_scrolling.py test_layout_help.py test_calendar_popup.py -v`
Expected: All tests PASS.

- [ ] **Step 6: Commit**

```bash
git add qtile/calendar_popup.py qtile/test_calendar_popup.py
git commit -m "Add comma/period/less/greater keybindings for calendar popup paging"
```
