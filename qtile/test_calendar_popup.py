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
    title = calendar_popup.format_month_title(7, 2026, cal_output=JULY_2026)
    assert f'<span foreground="{calendar_popup.MONTH_COLOR}">' in title
    assert 'July 2026' in title


def test_title_reflects_the_requested_month_and_year():
    title = calendar_popup.format_month_title(7, 2026, cal_output=JULY_2026)
    assert 'July 2026' in title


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
    assert by_name['body'].text == calendar_popup.format_calendar_grid(
        today.month, today.year, today=today,
    )


def test_page_updates_title_and_body_controls():
    popup = calendar_popup._build_popup(None)
    by_name = {c.name: c for c in popup.controls}
    today = datetime.date.today()

    popup._page(delta_months=1)

    next_month = today.month + 1 if today.month < 12 else 1
    next_year = today.year if today.month < 12 else today.year + 1
    assert calendar_popup.format_month_title(next_month, next_year) == by_name['title'].text
    assert by_name['body'].text == calendar_popup.format_calendar_grid(
        next_month, next_year, today=today,
    )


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
    fake_popup.popup.win.process_key_press(keysyms['escape'])

    assert original.__self__.calls == [keysyms['escape']]
