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
    assert f'<span foreground="{calendar_popup.TODAY_COLOR}">15 </span>' in body


def test_no_day_highlighted_when_viewing_a_different_month():
    body = calendar_popup.format_calendar_body(
        month=7, year=2026, today=datetime.date(2026, 8, 15), cal_output=JULY_2026,
    )
    assert f'<b><span foreground="{calendar_popup.TODAY_COLOR}">' not in body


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


def test_build_popup_constructs_grid_with_correct_structure():
    """Test that _build_popup creates a PopupGridLayout with expected structure.
    Catches regressions where rows/cols or control count might be accidentally
    changed."""
    popup = calendar_popup._build_popup(None)
    assert popup.rows == 1
    assert popup.cols == 1
    assert len(popup.controls) == 1


def test_build_popup_control_has_required_properties():
    """Test that the popup's control has markup=True and can_focus=True.
    These are critical: markup=True renders HTML colors correctly; can_focus=True
    enables Escape-to-dismiss (PopupGridLayout only wires keyboard handling when
    at least one control is focusable)."""
    popup = calendar_popup._build_popup(None)
    control = popup.controls[0]

    # markup=True allows HTML span tags for colors to render correctly
    assert control.markup is True

    # can_focus=True enables PopupGridLayout to wire up keyboard handling for Escape
    assert control.can_focus

    # text should be set to the calendar body (non-empty, contains current year)
    expected_text = calendar_popup.format_calendar_body()
    assert control.text == expected_text
    assert str(datetime.date.today().year) in control.text
