from __future__ import annotations

import datetime
import subprocess

from libqtile import hook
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


POPUP_WIDTH = 230
POPUP_HEIGHT = 210
MARGIN = 10
X_OFFSET = -9
Y_OFFSET = 47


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
        # TEMPORARY: disable Escape-to-close so the popup only closes via
        # a clock re-click, to hold it open for screenshots.
        keymap={'close': []},
        controls=[
            PopupText(
                text=text,
                markup=True,
                row=0, col=0,
                h_align='center',
                v_align='top',
                fontsize=16,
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
        # PopupGridLayout.show() subscribes client_focus/focus_change,
        # which fire on ANY focus change (e.g. focus-follows-mouse from
        # mouse_screen_focus.py) and close the popup. Undo that.
        hook.unsubscribe.client_focus(popup.focus_change)
        hook.unsubscribe.focus_change(popup.focus_change)

    return show_calendar
