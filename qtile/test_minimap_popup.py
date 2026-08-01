from libqtile.config import ScreenRect

import minimap_popup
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


class FakeGroup:
    def __init__(self):
        self.current_window = None
        self.layout = None

    def focus(self, win, warp=True):
        if self.layout:
            self.layout.focus(win)
        self.current_window = win

    def layout_all(self):
        pass


def make_layout():
    layout = scrolling.Scrolling()
    fake_group = FakeGroup()
    layout._group = fake_group
    fake_group.layout = layout
    return layout


def render(layout, windows, screen_rect=SCREEN):
    layout.layout(windows, screen_rect)


def test_geometry_reports_one_entry_per_row_including_trailing_empty():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert len(geometry) == 2
    assert geometry[1].segments == []
    assert geometry[1].is_active_row is False


def test_geometry_reports_segment_fractions_and_focused_column():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].segments == [(0.5, False), (0.5, True)]
    assert geometry[0].is_active_row is True


def test_geometry_marks_the_correct_row_active():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].is_active_row is False
    assert geometry[1].is_active_row is True


def test_geometry_has_no_viewport_before_the_layout_is_ever_configured():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    # No render() call: layout._screen_rect is still None.

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].viewport is None


def test_geometry_has_no_viewport_on_inactive_rows():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].viewport is None
    assert geometry[1].viewport is not None


def test_geometry_viewport_reflects_scroll_position():
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(3)]
    for w in windows:
        layout.add_client(w)
        render(layout, windows)
    layout.focus(windows[0])
    render(layout, windows)
    layout.right()
    layout.right()
    render(layout, windows)

    geometry = minimap_popup.build_minimap_geometry(layout)

    # 3 columns * 0.5 * 1200px = 600px each, total row width 1800px.
    # After scrolling to the 3rd column, x_offset == 600 (see
    # test_scrolling.py's test_configure_hides_columns_fully_off_screen
    # for the identical scroll math worked out in detail).
    assert geometry[0].viewport == (600 / 1800, 1.0)


def test_geometry_no_viewport_on_the_trailing_empty_row_even_if_active():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    render(layout, [a])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[1].is_active_row is True
    assert geometry[1].viewport is None


def test_fractions_to_spans_sums_exactly_to_total_cols():
    spans = minimap_popup._fractions_to_spans([1 / 3, 1 / 3, 1 / 3], 100)
    assert sum(span for _, span in spans) == 100


def test_fractions_to_spans_has_no_gaps_or_overlaps():
    spans = minimap_popup._fractions_to_spans([0.5, 0.3, 0.2], 100)
    offset = 0
    for col_offset, col_span in spans:
        assert col_offset == offset
        offset += col_span
    assert offset == 100


def test_fractions_to_spans_single_full_width_column():
    spans = minimap_popup._fractions_to_spans([1.0], 100)
    assert spans == [(0, 100)]


def test_build_popup_makes_one_band_per_scrolling_row():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = minimap_popup._build_popup(None, layout)

    # 2 Scrolling rows (the row with "a" plus the trailing empty row).
    expected_height = 2 * minimap_popup.MARGIN + 2 * minimap_popup.BAND_HEIGHT
    assert popup.height == expected_height


def test_build_popup_normalizes_column_fractions_to_the_row_total():
    """width_fraction is a fraction of screen width, not of the row --
    a row of 4 default-width columns sums to 2.0, not 1.0. Segment
    pixel widths must be normalized by the row's total so they never
    overflow the popup's content width."""
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
    render(layout, windows)

    popup = minimap_popup._build_popup(None, layout)

    content_width = minimap_popup.POPUP_WIDTH - 2 * minimap_popup.MARGIN
    col_controls = [c for c in popup.controls if c.name.startswith("row0_col")]
    total_width = sum(c.width for c in col_controls)
    assert total_width == content_width
    for c in col_controls:
        assert c.pos_x >= minimap_popup.MARGIN
        assert c.pos_x + c.width <= minimap_popup.MARGIN + content_width


def test_build_popup_control_count_matches_columns_plus_viewport():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])
    layout.right()
    render(layout, [a, b])

    popup = minimap_popup._build_popup(None, layout)

    # Row 0: 2 column segments + 1 viewport indicator (it's active and
    # has columns). Row 1 (trailing empty): 1 placeholder control.
    assert len(popup.controls) == 2 + 1 + 1


def test_build_popup_disables_escape_close():
    """Escape closing the popup directly (bypassing make_show_minimap's
    own _close()) would leak the registered change listener and
    layout_change hook subscription -- see the comment on the
    PopupAbsoluteLayout(...) call in _build_popup."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = minimap_popup._build_popup(None, layout)

    assert popup.keys['close'] == []


def test_build_popup_disables_keyboard_navigation():
    """Nothing in this popup is focusable/keyboard-navigable -- keeping
    keyboard_navigation off means show() never subscribes the
    client_focus/focus_change hooks that would otherwise kill the popup
    on every Scrolling navigation command (each one calls
    self.group.focus(...), which fires focus_change)."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = minimap_popup._build_popup(None, layout)

    assert popup.keyboard_navigation is False


def test_build_popup_empty_row_gets_a_single_placeholder_control():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = minimap_popup._build_popup(None, layout)

    names = {c.name for c in popup.controls}
    assert "row1_empty" in names
    assert not any(n.startswith("row1_col") for n in names)


def test_make_show_minimap_is_a_noop_on_a_non_scrolling_layout():
    """Can't easily fake a full qtile.current_screen.group.layout chain
    here without a live qtile instance -- this is exercised end-to-end
    only via manual Xephyr verification. This test just confirms the
    factory returns a callable LazyCall without raising."""
    show_minimap = minimap_popup.make_show_minimap()
    assert show_minimap is not None
