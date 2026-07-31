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
