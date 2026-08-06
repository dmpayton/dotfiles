from libqtile.config import ScreenRect

from qconfig import scrolling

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
    layout = scrolling.Scrolling()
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


def test_normalize_resets_every_column_in_every_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.grow_width()
    layout.active_row_index = 1
    layout.add_client(b)
    layout.shrink_width()

    layout.normalize()

    assert layout.rows[0].active_column.width_fraction == 0.5
    assert layout.rows[1].active_column.width_fraction == 0.5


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
    layout = scrolling.Scrolling()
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


def test_configure_clips_a_column_straddling_the_screen_edge():
    """A full-width column followed by a half-width one sums to 1.5
    screens. Focusing the second column scrolls x_offset to 0.5 screens
    (600px), leaving the first column spanning -600..600 -- half of it
    off-screen to the left. Without clipping, place() would be called
    with x=-600, width=1200, bleeding 600px onto whatever is physically
    to the left of this screen; it must instead be cut off at the
    screen's own left edge."""
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    render(layout, [a, b])
    layout.grow_width()  # "a": 0.5 -> 2/3 -> 1.0
    layout.grow_width()
    layout.add_client(b)
    render(layout, [a, b])
    layout.focus(b)
    render(layout, [a, b])

    assert layout.rows[0].x_offset == 600
    assert a.hidden is False
    assert a.x == 0
    assert a.x + a.width + layout.border_width * 2 == 600


def test_configure_hides_a_column_clipped_narrower_than_the_border():
    """If a straddling column's on-screen sliver is <= border_width * 2,
    there's nothing meaningful to render -- treat it as hidden instead of
    computing a negative width for place()."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])
    layout.grow_width()
    layout.grow_width()
    render(layout, [a])
    row = layout.rows[0]
    assert row.columns[0].width_fraction == 1.0
    row.x_offset = 1198  # sliver of column "a" still on-screen: 2px < border_width*2 (4px)
    render(layout, [a])
    assert a.hidden is True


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


def test_focus_first_and_focus_last_are_exposed_commands():
    layout = scrolling.Scrolling()
    commands = layout.commands()
    assert "focus_first" in commands
    assert "focus_last" in commands


def test_focus_first_jumps_to_first_window_in_first_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)

    layout.focus_first()

    assert layout._group.current_window is a
    assert layout.active_row_index == 0


def test_focus_last_jumps_to_last_window_in_last_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0

    layout.focus_last()

    assert layout._group.current_window is b
    assert layout.active_row_index == 1


def test_shuffle_up_swaps_active_row_with_row_above():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)

    layout.shuffle_up()

    assert [col.window.name for col in layout.rows[0].columns] == ["b"]
    assert [col.window.name for col in layout.rows[1].columns] == ["a"]
    assert layout.active_row_index == 0
    assert layout._group.current_window is b


def test_shuffle_up_at_top_row_is_noop():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)

    layout.shuffle_up()

    assert [col.window.name for col in layout.rows[0].columns] == ["a"]


def test_shuffle_down_swaps_active_row_with_row_below():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 2
    layout.add_client(c)
    layout.active_row_index = 0

    layout.shuffle_down()

    assert [col.window.name for col in layout.rows[0].columns] == ["b"]
    assert [col.window.name for col in layout.rows[1].columns] == ["a"]
    assert [col.window.name for col in layout.rows[2].columns] == ["c"]
    assert layout.active_row_index == 1


def test_shuffle_down_never_swaps_in_the_trailing_empty_row():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    # rows: [row_with_a, trailing_empty_row]
    assert len(layout.rows) == 2

    layout.shuffle_down()

    assert [col.window.name for col in layout.rows[0].columns] == ["a"]
    assert layout.rows[-1].columns == []
    assert len(layout.rows) == 2


def test_maximize_expands_to_full_width_then_restores_previous():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.shrink_width()
    shrunk_fraction = layout.rows[0].active_column.width_fraction
    assert shrunk_fraction != 1.0

    layout.maximize()
    assert layout.rows[0].active_column.width_fraction == 1.0

    layout.maximize()
    assert layout.rows[0].active_column.width_fraction == shrunk_fraction


def test_manual_resize_after_maximize_clears_the_restore_point():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.maximize()
    assert layout.rows[0].active_column.width_fraction == 1.0

    # An explicit resize while maximized should replace the "restore to"
    # memory, not be silently discarded by a later maximize() toggle.
    layout.shrink_width()
    new_fraction = layout.rows[0].active_column.width_fraction

    layout.maximize()
    assert layout.rows[0].active_column.width_fraction == 1.0
    layout.maximize()
    assert layout.rows[0].active_column.width_fraction == new_fraction


def test_moving_group_to_narrower_screen_keeps_focused_column_visible():
    """Reproduces the bug where switching a group to a screen with a
    different width leaves row.x_offset stale (computed in the old
    screen's pixel scale), pushing windows out of view or off-screen."""
    wide = ScreenRect(0, 0, 1200, 800)
    narrow = ScreenRect(0, 0, 1024, 768)

    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(5)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows, wide)

    layout.focus(windows[0])
    render(layout, windows, wide)
    for _ in range(4):
        layout.right()
        render(layout, windows, wide)

    # Simulate the group being moved to a screen with a different
    # resolution -- no explicit scroll action happens in between, just a
    # relayout on the new screen_rect (as real qtile would trigger).
    render(layout, windows, narrow)

    for w in windows:
        if w.hidden:
            continue
        assert w.x >= narrow.x, f"{w.name} placed off the left edge: x={w.x}"
        assert w.x + w.width + layout.border_width * 2 <= narrow.x + narrow.width, (
            f"{w.name} placed off the right edge: x={w.x} width={w.width}"
        )


def test_set_change_listener_invoked_on_state_change():
    layout = make_layout()
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    a = FakeWindow("a")
    layout.add_client(a)

    assert calls == [1]


def test_clear_change_listener_stops_notifications():
    layout = make_layout()
    calls = []
    layout.set_change_listener(lambda: calls.append(1))
    layout.clear_change_listener()

    a = FakeWindow("a")
    layout.add_client(a)

    assert calls == []


def test_no_op_left_does_not_notify():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.left()  # already at index 0: no-op

    assert calls == []


def test_notify_fires_for_group_focus_commands():
    """Covers the commands that call self.group.focus(...) instead of
    self.group.layout_all() -- next/previous/left/right/focus_first/
    focus_last -- which the naive "wrap layout_all()" approach would
    have missed entirely."""
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.next()
    assert calls == [1]

    layout.previous()
    assert calls == [1, 1]

    layout.right()
    assert calls == [1, 1, 1]

    layout.left()
    assert calls == [1, 1, 1, 1]

    layout.focus_last()
    assert calls == [1, 1, 1, 1, 1]

    layout.focus_first()
    assert calls == [1, 1, 1, 1, 1, 1]


def test_notify_fires_for_layout_all_commands():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.grow_width()
    assert calls == [1]
    layout.shrink_width()
    assert calls == [1, 1]
    layout.reset_width()
    assert calls == [1, 1, 1]
    layout.maximize()
    assert calls == [1, 1, 1, 1]
    layout.normalize()
    assert calls == [1, 1, 1, 1, 1]
    layout.bulk_grow_width()
    assert calls == [1, 1, 1, 1, 1, 1]
    layout.bulk_shrink_width()
    assert calls == [1, 1, 1, 1, 1, 1, 1]


def test_notify_fires_for_row_switching_and_shuffle_commands():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    layout.active_row_index = 0
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.down()
    assert calls == [1]
    layout.up()
    assert calls == [1, 1]
    layout.shuffle_down()
    assert calls == [1, 1, 1]
    layout.shuffle_up()
    assert calls == [1, 1, 1, 1]


def test_notify_fires_for_shuffle_left_right_and_move_commands():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.shuffle_left()
    assert calls == [1]
    layout.shuffle_right()
    assert calls == [1, 1]
    layout.move_down()
    assert calls == [1, 1, 1]
    layout.move_up()
    assert calls == [1, 1, 1, 1]


def test_notify_fires_for_move_to_start_and_move_to_end_commands():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(c)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.move_to_start()  # c starts last: takes effect
    assert calls == [1]
    layout.move_to_end()  # c is now first, not last: takes effect
    assert calls == [1, 1]


def test_notify_fires_for_toggle_center_focus():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.toggle_center_focus()
    assert calls == [1]
    layout.toggle_center_focus()
    assert calls == [1, 1]


def test_notify_fires_for_remove():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    layout.remove(a)

    assert calls == [1]


def test_layout_call_does_not_notify():
    """Scrolling.layout() is qtile's per-frame relayout entry point,
    called on every redraw -- not a user-initiated change. It must
    never fire the change listener, or every screen redraw (idle or
    not) would rebuild the minimap popup."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    calls = []
    layout.set_change_listener(lambda: calls.append(1))

    render(layout, [a])

    assert calls == []


def test_focus_change_does_not_shift_an_already_visible_neighbor_by_a_rounding_pixel():
    # At screen_width=1463 with 5 default (0.5-fraction) columns, columns 3
    # and 4 each independently round to 732px -- correct individually, but
    # 732+732=1464 is 1px wider than the 1463px screen, so the two can never
    # both be fully visible at once. Switching focus between exactly this
    # pair must not shift the window that was already on screen; the 1px
    # of unavoidable overlap should be absorbed by the newly-focused
    # column instead.
    screen = ScreenRect(0, 0, 1463, 915)
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(5)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows, screen_rect=screen)

    layout.focus(windows[3])
    render(layout, windows, screen_rect=screen)
    w3_before = (windows[3].x, windows[3].width)

    layout.focus(windows[4])
    render(layout, windows, screen_rect=screen)
    w3_after = (windows[3].x, windows[3].width)

    assert w3_before == w3_after


def test_scroll_into_view_edge_aligns_by_default():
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
    # Unchanged from today: edge-align scrolls just enough to bring the
    # active column (index 2, spanning 1200..1800) flush with the right
    # edge of the 1200px screen.
    assert layout.rows[0].x_offset == 600


def test_scroll_into_view_centers_the_active_column_when_enabled():
    layout = scrolling.Scrolling(center_focused_column=True)
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)
    # Column 2 spans 1200..1800 (600px wide); centering it in a 1200px
    # screen means the screen shows 900..2100, i.e. x_offset == 900.
    assert layout.rows[0].x_offset == 900


def test_focus_change_does_not_shift_window_placement_when_row_exactly_fills_screen():
    # At screen_width=1919, two 0.5-fraction columns each independently
    # round to 960px (round(959.5) == 960, banker's rounding), summing to
    # 1920 -- 1px more than the actual 1919px screen -- even though the
    # fractions sum to exactly 1.0. That spurious overflow must not make
    # a pure focus() call shift any window's placement.
    screen = ScreenRect(0, 0, 1919, 800)
    layout = make_layout()
    a, b = FakeWindow('a'), FakeWindow('b')
    layout.add_client(a)
    render(layout, [a], screen_rect=screen)
    layout.add_client(b)
    render(layout, [a, b], screen_rect=screen)

    layout.focus(a)
    render(layout, [a, b], screen_rect=screen)
    before = (a.x, a.width, b.x, b.width)

    layout.focus(b)
    render(layout, [a, b], screen_rect=screen)
    after = (a.x, a.width, b.x, b.width)

    assert before == after


def test_centering_has_no_effect_when_the_row_already_fits_on_screen():
    layout = scrolling.Scrolling(center_focused_column=True)
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.shrink_width()
    layout.shrink_width()
    layout.focus(a)
    layout.shrink_width()
    layout.shrink_width()
    render(layout, [a, b])
    # Both columns at 1/3 width (400px each on a 1200px screen); total
    # 800px < screen width, so the row-fits-on-screen branch forces
    # x_offset back to 0 regardless of the centering calculation.
    assert layout.rows[0].x_offset == 0


def test_toggle_center_focus_flips_the_flag_and_rescrolls():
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
    assert layout.center_focused_column is False
    assert layout.rows[0].x_offset == 600

    layout.toggle_center_focus()
    render(layout, windows)

    assert layout.center_focused_column is True
    assert layout.rows[0].x_offset == 900

    layout.toggle_center_focus()
    render(layout, windows)

    assert layout.center_focused_column is False
    assert layout.rows[0].x_offset == 600


def test_toggle_center_focus_resets_stale_offsets_on_every_row_not_just_active():
    """Regression test: toggling centering off used to only reset/rescroll
    the active row, leaving other rows' x_offset stuck at whatever stale
    centered value they last had. Since a column already inside that stale
    window doesn't trigger either edge-align branch in _scroll_into_view,
    the row would stay visibly center-scrolled even with centering off,
    until the user happened to focus a column that fell outside the stale
    window. toggle_center_focus() must correct every row up front."""
    layout = make_layout()
    row0_windows = [FakeWindow(f"r0-{i}") for i in range(4)]
    row1_windows = [FakeWindow(f"r1-{i}") for i in range(4)]
    all_win = row0_windows + row1_windows
    for w in row0_windows:
        layout.add_client(w)
        render(layout, all_win)
    layout.active_row_index = 1
    for w in row1_windows:
        layout.add_client(w)
        render(layout, all_win)

    # Move to the last column in each row and enable centering, so both
    # rows end up with a non-zero, non-default x_offset.
    layout.active_row_index = 0
    layout.focus(row0_windows[0])
    layout.right()
    layout.right()
    layout.active_row_index = 1
    layout.focus(row1_windows[0])
    layout.right()
    layout.right()
    render(layout, all_win)

    layout.toggle_center_focus()  # enable centering while row 1 is active
    render(layout, all_win)
    assert layout.center_focused_column is True
    assert layout.rows[0].x_offset == 900
    assert layout.rows[1].x_offset == 900

    # Switch to row 0 without re-centering it (simulates a row nobody has
    # revisited since centering was turned on).
    layout.active_row_index = 0
    render(layout, all_win)
    assert layout.rows[0].x_offset == 900  # still stale-centered

    # Toggle centering off while row 0 is active: row 1's offset must also
    # be corrected even though it isn't the active row.
    layout.toggle_center_focus()
    render(layout, all_win)

    assert layout.center_focused_column is False
    assert layout.rows[0].x_offset == 600
    assert layout.rows[1].x_offset == 600


def test_move_to_start_moves_active_column_to_the_front():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(c)
    layout.move_to_start()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["c", "a", "b"]
    assert row.active_column.window is c
    assert row.active_index == 0


def test_move_to_end_moves_active_column_to_the_back():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    for w in (a, b, c):
        layout.add_client(w)
    layout.focus(a)
    layout.move_to_end()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["b", "c", "a"]
    assert row.active_column.window is a
    assert row.active_index == 2


def test_move_to_start_is_a_noop_when_already_first():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    layout.move_to_start()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["a", "b"]
    assert row.active_index == 0


def test_move_to_end_is_a_noop_when_already_last():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(b)
    layout.move_to_end()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["a", "b"]
    assert row.active_index == 1


def test_move_to_start_and_end_are_noops_on_a_single_column_row():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.move_to_start()
    layout.move_to_end()
    row = layout.rows[0]
    assert [col.window.name for col in row.columns] == ["a"]
    assert row.active_index == 0


def test_bulk_grow_width_resizes_every_column_in_the_row():
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    layout.add_client(a)
    layout.add_client(b)
    layout.add_client(c)
    layout.focus(a)
    row = layout.rows[0]
    assert [col.width_fraction for col in row.columns] == [0.5, 0.5, 0.5]

    layout.bulk_grow_width()

    assert [col.width_fraction for col in row.columns] == [2 / 3, 2 / 3, 2 / 3]


def test_bulk_shrink_width_resizes_every_column_in_the_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]

    layout.bulk_shrink_width()

    assert [col.width_fraction for col in row.columns] == [1 / 3, 1 / 3]


def test_bulk_grow_width_clamps_at_the_top_preset_without_mutating_the_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]
    layout.grow_width()
    layout.grow_width()
    assert row.active_column.width_fraction == 1.0
    row.columns[1].width_fraction = 1 / 3  # distinct value, to prove it's untouched

    layout.bulk_grow_width()

    assert row.columns[0].width_fraction == 1.0
    assert row.columns[1].width_fraction == 1 / 3


def test_bulk_shrink_width_clamps_at_the_bottom_preset_without_mutating_the_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]
    layout.shrink_width()
    assert row.active_column.width_fraction == 1 / 3
    row.columns[1].width_fraction = 1.0  # distinct value, to prove it's untouched

    layout.bulk_shrink_width()

    assert row.columns[0].width_fraction == 1 / 3
    assert row.columns[1].width_fraction == 1.0


def test_bulk_resize_clears_pre_maximize_fraction_on_every_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    layout.focus(a)
    row = layout.rows[0]
    row.columns[1].pre_maximize_fraction = 0.5  # simulate b having been maximized

    layout.bulk_grow_width()

    assert row.columns[0].pre_maximize_fraction is None
    assert row.columns[1].pre_maximize_fraction is None
