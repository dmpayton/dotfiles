from libqtile.config import ScreenRect

import scrolling

SCREEN = ScreenRect(0, 0, 1200, 800)


class FakeWindow:
    def __init__(self, name):
        self.name = name
        self.has_focus = False
        self.hidden = None
        self.x = self.y = self.width = self.height = self.borderwidth = None
        self.bordercolor = None

    def place(self, x, y, width, height, borderwidth, bordercolor, margin=None):
        self.x, self.y, self.width, self.height = x, y, width, height
        self.borderwidth, self.bordercolor = borderwidth, bordercolor

    def hide(self):
        self.hidden = True

    def unhide(self):
        self.hidden = False

    def __repr__(self):
        return f"FakeWindow({self.name!r})"


class FakeGroup:
    def __init__(self):
        self.current_window = None
        self.layout_all_calls = 0
        self.focus_calls = 0
        self.layout = None

    def focus(self, win, warp=True):
        if self.layout:
            self.layout.focus(win)
        self.current_window = win
        self.focus_calls += 1

    def layout_all(self):
        self.layout_all_calls += 1


def make_layout():
    layout = scrolling.ScrollingRows()
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    return layout


def render(layout, windows, screen_rect=SCREEN):
    layout.layout(windows, screen_rect)


def all_windows(layout):
    return [c.window for row in layout.rows for c in row.columns]


def test_add_client_places_window_at_default_width():
    layout = make_layout()
    win = FakeWindow("one")
    layout.add_client(win)
    render(layout, [win])
    assert win.hidden is False
    assert win.x == 0
    assert win.width == round(0.5 * 1200) - layout.border_width * 2


def test_new_window_inserts_after_focused_column():
    layout = make_layout()
    one, two, three = FakeWindow("one"), FakeWindow("two"), FakeWindow("three")
    layout.add_client(one)
    layout.add_client(two)
    layout.focus(one)
    layout.add_client(three)
    row = layout.rows[0]
    assert [c.window.name for c in row.columns] == ["one", "three", "two"]
    assert row.active_column.window is three


def test_rows_always_have_one_trailing_empty_row():
    layout = make_layout()
    win = FakeWindow("one")
    layout.add_client(win)
    assert len(layout.rows) == 2
    assert layout.rows[-1].columns == []


def test_remove_last_window_in_non_trailing_row_prunes_it():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.remove(a)
    assert len(layout.rows) == 2
    assert [c.window.name for c in layout.rows[0].columns] == ["b"]
    assert layout.rows[1].columns == []
    assert layout.active_row_index == 0


def test_focus_next_and_previous_do_not_wrap():
    layout = make_layout()
    one, two = FakeWindow("one"), FakeWindow("two")
    layout.add_client(one)
    layout.add_client(two)
    assert layout.focus_next(two) is None
    assert layout.focus_previous(one) is None
    assert layout.focus_next(one) is two
    assert layout.focus_previous(two) is one


def test_next_and_previous_focus_group():
    layout = make_layout()
    one, two = FakeWindow("one"), FakeWindow("two")
    layout.add_client(one)
    layout.add_client(two)
    layout.focus(one)
    layout.next()
    assert layout._group.current_window is two
    layout.previous()
    assert layout._group.current_window is one


def test_configure_hides_windows_not_in_active_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, all_windows(layout))
    assert a.hidden is True
    assert b.hidden is False


def test_left_and_right_stop_at_row_edges():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.left()
    layout.left()
    assert layout.rows[0].active_index == 0
    layout.right()
    layout.right()
    layout.right()
    assert layout.rows[0].active_index == 1


def test_right_scrolls_viewport_to_keep_focused_column_visible():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        # Render after each add, like real qtile does (add_client is
        # followed by a relayout) -- screen_rect must be known before
        # add_client's implicit scroll bookkeeping is meaningful.
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)
    assert layout.rows[0].active_index == 2
    focused = windows[2]
    assert focused.hidden is False
    assert focused.x >= 0
    assert focused.x + focused.width + layout.border_width * 2 <= SCREEN.width


def test_left_scrolls_viewport_back():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    for _ in range(3):
        layout.right()
    layout.left()
    render(layout, windows)
    assert layout.rows[0].active_index == 2
    focused = windows[2]
    assert focused.x >= 0
    assert focused.x + focused.width + layout.border_width * 2 <= SCREEN.width


def test_down_switches_to_next_row_and_focuses_its_window():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.down()
    assert layout.active_row_index == 1
    assert layout._group.current_window is b


def test_down_onto_trailing_empty_row_relayouts_without_focusing():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout_all_calls_before = layout._group.layout_all_calls
    focus_calls_before = layout._group.focus_calls
    layout.down()
    assert layout.active_row_index == 1
    assert layout._group.layout_all_calls > layout_all_calls_before
    assert layout._group.focus_calls == focus_calls_before


def test_up_and_down_do_not_wrap_past_edges():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.up()
    assert layout.active_row_index == 0
    layout.down()
    layout.down()
    assert layout.active_row_index == 1


def test_configure_after_down_hides_previous_row_and_shows_new_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.down()
    render(layout, all_windows(layout))
    assert a.hidden is True
    assert b.hidden is False


def test_grow_width_cycles_through_presets_and_clamps():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    assert layout.rows[0].active_column.width_fraction == 0.5
    layout.grow_width()
    assert layout.rows[0].active_column.width_fraction == 2 / 3
    layout.grow_width()
    assert layout.rows[0].active_column.width_fraction == 1.0
    layout.grow_width()
    assert layout.rows[0].active_column.width_fraction == 1.0


def test_shrink_width_cycles_through_presets_and_clamps():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.shrink_width()
    assert layout.rows[0].active_column.width_fraction == 1 / 3
    layout.shrink_width()
    assert layout.rows[0].active_column.width_fraction == 1 / 3


def test_reset_width_restores_default():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.grow_width()
    layout.grow_width()
    layout.reset_width()
    assert layout.rows[0].active_column.width_fraction == 0.5


def test_shuffle_right_swaps_with_next_column():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(a)
    layout.shuffle_right()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["b", "a", "c"]
    assert row.active_column.window is a


def test_shuffle_left_swaps_with_previous_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.shuffle_left()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["b", "a"]
    assert row.active_column.window is b


def test_shuffle_stops_at_row_edges():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    layout.shuffle_left()
    assert [col.window.name for col in layout.rows[0].columns] == ["a", "b"]


def test_move_down_repacks_when_source_row_empties():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.move_down()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["a"]
    assert layout.rows[-1].columns == []
    assert len(layout.rows) == 2
    assert layout._group.current_window is a


def test_move_down_to_existing_row_inserts_after_its_focused_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    layout.move_down()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["b", "a"]
    assert layout.rows[-1].columns == []
    assert len(layout.rows) == 2
    assert layout._group.current_window is a


def test_move_up_relocates_window_to_row_above():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.move_up()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["a", "b"]
    assert layout.rows[-1].columns == []
    assert len(layout.rows) == 2
    assert layout._group.current_window is b


def test_move_up_at_top_row_is_noop():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.move_up()
    assert layout.active_row_index == 0
    assert [col.window.name for col in layout.rows[0].columns] == ["a"]


def test_move_down_from_trailing_empty_row_is_noop():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.move_down()
    assert layout.active_row_index == 1
    assert layout.rows[0].columns[0].window.name == "a"


def test_next_and_previous_are_exposed_commands():
    layout = scrolling.ScrollingRows()
    commands = layout.commands()
    assert "next" in commands
    assert "previous" in commands


def test_configure_hides_columns_fully_off_screen():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)
    # Each column is 600px wide on a 1200px screen; after scrolling to
    # active index 2, x_offset == 600, so window "0" (spanning -600..0)
    # is scrolled fully out of view to the left, while "3" (spanning
    # 1200..1800) is fully out of view to the right.
    assert windows[0].hidden is True
    assert windows[3].hidden is True
    assert windows[1].hidden is False
    assert windows[2].hidden is False
    for w in (windows[1], windows[2]):
        assert w.x >= 0
        assert w.x + w.width + layout.border_width * 2 <= SCREEN.width


def test_remove_non_focused_column_does_not_shift_active_index():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(c)
    row = layout.rows[0]
    assert row.active_column.window is c
    layout.remove(a)
    assert [col.window.name for col in row.columns] == ["b", "c"]
    assert row.active_column.window is c


def test_remove_column_before_active_shifts_active_index_down():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(c)
    row = layout.rows[0]
    layout.remove(a)
    assert row.active_index == 1
    assert row.active_column.window is c


def test_x_offset_clamps_down_when_row_content_shrinks():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    layout.right()
    render(layout, windows)
    row = layout.rows[0]
    assert row.x_offset > 0
    # Shrink every column so total row width drops well below screen width
    # (4 columns * 0.2 * 1200 = 960px < 1200px screen width).
    for col in row.columns:
        col.width_fraction = 0.2
    remaining = [w for w in windows if row.index_of(w) is not None]
    layout._scroll_into_view(row)
    render(layout, remaining)
    assert row.x_offset == 0
    for w in remaining:
        assert w.hidden is False
        assert w.x >= 0
        assert w.x + w.width + layout.border_width * 2 <= SCREEN.width
