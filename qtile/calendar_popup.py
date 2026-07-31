from __future__ import annotations

import datetime
import subprocess

from libqtile import hook
from libqtile.backend.x11.xkeysyms import keysyms
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText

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


def format_month_title(month: int, year: int, cal_output: str | None = None) -> str:
    if cal_output is None:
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
        cal_output = subprocess.check_output(
            ['cal', str(state['month']), str(state['year'])], text=True,
        )
        title_text = format_month_title(state['month'], state['year'], cal_output=cal_output)
        body_text = format_calendar_grid(
            state['month'], state['year'], today=state['today'], cal_output=cal_output,
        )
        if popup.configured:
            popup.update_controls(title=title_text, body=body_text)
        else:
            # popup.update_controls() assigns via the PopupText.text
            # property setter, which writes through to a Pango layout that
            # only exists after the popup has been configured against a
            # real X connection (i.e. after popup.show()). Before that
            # (e.g. in tests constructing with qtile=None, or if _page is
            # somehow invoked pre-show), fall back to setting the
            # underlying attribute directly -- mirroring what PopupText
            # itself does in __init__.
            by_name = {c.name: c for c in popup.controls}
            by_name['title']._text = title_text
            by_name['body']._text = body_text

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
        close_on_click=False,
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


def make_show_calendar():
    """Build the clock-click callback. Toggle behaviour: if a popup from a
    previous call is still open, closes it instead of opening a second
    one (mirrors layout_help.make_show_layout_help).

    TEMPORARY: click-outside/focus-change and Escape are disabled below so
    the popup only closes via a clock re-click, to hold it open for
    screenshots while the design is finalized."""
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
        popup.show(x=X_OFFSET, y=Y_OFFSET, relative_to=3, relative_to_bar=False)
        _wrap_key_press(popup, popup._page)
        # PopupGridLayout.show() subscribes client_focus/focus_change,
        # which fire on ANY focus change (e.g. focus-follows-mouse from
        # mouse_screen_focus.py) and close the popup. Undo that.
        hook.unsubscribe.client_focus(popup.focus_change)
        hook.unsubscribe.focus_change(popup.focus_change)

    return show_calendar
