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
