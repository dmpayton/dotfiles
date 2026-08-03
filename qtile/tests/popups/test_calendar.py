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
