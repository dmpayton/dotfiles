from libqtile.config import ScreenRect

from qconfig.popups import scrolling_minimap as minimap_popup
from qconfig.popups.scrolling_minimap import ScrollingMinimapPopup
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


def test_geometry_reports_each_rows_own_remembered_focus_even_when_inactive():
    """Row 0 still has its own active_column (each row tracks one
    independently) even though it isn't the layout's active row -- the
    popup uses is_active_row alongside this to tell "this row's own
    remembered focus" (accent colour) apart from "the layout's truly
    active column" (foreground colour)."""
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    layout.add_client(a)
    layout.add_client(b)
    layout.active_row_index = 1
    layout.add_client(c)
    render(layout, [a, b, c])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[0].is_active_row is False
    assert geometry[0].segments == [(0.5, False), (0.5, True)]
    assert geometry[1].is_active_row is True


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
    # After scrolling to the 3rd column, x_offset == 600. Screen width
    # is 1200px, so start == 600/1200 == 0.5 screens, and the viewport
    # always spans exactly one screen (end == start + 1.0).
    assert geometry[0].viewport == (600 / 1200, 600 / 1200 + 1.0)


def test_geometry_has_a_full_screen_viewport_on_an_active_empty_trailing_row():
    """Scrolled onto the trailing empty row -- there are no columns,
    but the real screen still shows exactly one screen's worth of
    (empty) space there, so it still gets a viewport."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    render(layout, [a])

    geometry = minimap_popup.build_minimap_geometry(layout)

    assert geometry[1].is_active_row is True
    assert geometry[1].viewport == (0.0, 1.0)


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


def test_fractions_to_spans_does_not_require_the_sum_to_be_one():
    # Half a screen: ends at 50, not stretched to fill total_width.
    assert minimap_popup._fractions_to_spans([0.5], 100) == [(0, 50)]
    # Two screens: extends to 200, past total_width, uncapped.
    spans = minimap_popup._fractions_to_spans([1.0, 1.0], 100)
    assert spans == [(0, 100), (100, 100)]


def test_build_popup_omits_the_inactive_trailing_empty_row_from_height():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # trailing empty row exists but isn't active

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    track_height = popup_config.screen_height
    expected_height = 2 * popup_config.margin + track_height
    assert popup.height == expected_height


def test_build_popup_makes_one_band_per_visible_scrolling_row():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.active_row_index = 1
    layout.add_client(b)
    render(layout, [a, b])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    track_height = popup_config.screen_height
    # 2 populated Scrolling rows, both shown regardless of which is active.
    expected_height = 2 * popup_config.margin + 2 * track_height + popup_config.gap
    assert popup.height == expected_height


def test_content_width_matches_the_real_screens_aspect_ratio():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # SCREEN = ScreenRect(0, 0, 1200, 800)

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height)

    assert width == round(screen_height * (1200 / 800))


def test_content_width_falls_back_to_a_default_aspect_before_any_configure():
    layout = make_layout()

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height)

    assert width == round(screen_height * minimap_popup.DEFAULT_ASPECT_RATIO)


class FakeScreen:
    def __init__(self, width, height):
        self.width = width
        self.height = height


class FakeQtile:
    def __init__(self, screen):
        self.current_screen = screen


def test_content_width_prefers_live_qtile_current_screen_before_layout_configured():
    """Before the layout has ever been configured against a real screen,
    a live qtile instance's actual current screen dimensions should be
    used instead of the hardcoded DEFAULT_ASPECT_RATIO guess."""
    layout = make_layout()
    qtile = FakeQtile(FakeScreen(1600, 900))

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height, qtile)

    assert width == round(screen_height * (1600 / 900))


def test_content_width_prefers_the_layouts_own_configured_screen_over_qtiles():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # SCREEN = ScreenRect(0, 0, 1200, 800)
    qtile = FakeQtile(FakeScreen(1600, 900))  # different from the layout's own screen

    screen_height = 200
    width = minimap_popup._content_width(layout, screen_height, qtile)

    assert width == round(screen_height * (1200 / 800))


def test_build_popup_scales_columns_to_true_screen_width_not_the_row_total():
    """width_fraction is a fraction of one screen width, and
    content_width represents exactly one screen -- a single window at
    50% must draw at half of content_width, not stretched to fill the
    whole row, so the popup shows real proportions rather than
    normalizing every row to look "full" regardless of how much of the
    screen its windows actually occupy."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.shrink_width()  # 1/3 preset
    render(layout, [a])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    content_width = minimap_popup._content_width(layout, popup_config.screen_height)
    col = next(c for c in popup.controls if c.name == "row0_col0")
    span_width = round((1 / 3) * content_width)
    assert col.width == max(1, span_width - popup_config.gap)


def test_build_popup_colors_focus_by_row_activeness():
    """The layout's truly active column (active row + row's own focus)
    uses focused_color; another row's own remembered focus uses
    row_focus_color; everything else uses unfocused_color."""
    layout = make_layout()
    a, b, c = FakeWindow("a"), FakeWindow("b"), FakeWindow("c")
    layout.add_client(a)
    layout.add_client(b)
    layout.active_row_index = 1
    layout.add_client(c)
    render(layout, [a, b, c])

    popup_config = ScrollingMinimapPopup(
        focused_color='#111111', row_focus_color='#222222', unfocused_color='#333333',
    )
    popup = popup_config._build_popup(None, layout)

    row0_col0 = next(c for c in popup.controls if c.name == "row0_col0")
    row0_col1 = next(c for c in popup.controls if c.name == "row0_col1")
    row1_col0 = next(c for c in popup.controls if c.name == "row1_col0")

    assert row0_col0.background == '#333333'
    assert row0_col1.background == '#222222'
    assert row1_col0.background == '#111111'


def test_build_popup_expands_to_fit_a_row_wider_than_one_screen():
    """A row of 4 default-width (0.5) columns sums to 2.0 screens --
    the popup must widen to show every column in full, not clip
    anything past a single screen's width."""
    layout = make_layout()
    windows = [FakeWindow(str(i)) for i in range(4)]
    for w in windows:
        layout.add_client(w)
    render(layout, windows)

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    screen_width = minimap_popup._content_width(layout, popup_config.screen_height)
    expected_content_width = round(2.0 * screen_width)
    assert popup.width == expected_content_width + 2 * popup_config.margin

    col_controls = sorted(
        (c for c in popup.controls if c.name.startswith("row0_col")),
        key=lambda c: c.pos_x,
    )
    last = col_controls[-1]
    # The last column ends at (or before) the popup's own right edge --
    # nothing is clipped past the popup's bounds.
    assert last.pos_x + last.width <= popup.width - popup_config.margin


def test_build_popup_control_count_matches_columns_plus_viewport():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])
    layout.right()
    render(layout, [a, b])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    # Row 0: 2 column segments + 1 viewport background block (it's
    # active and has columns). Row 1 (trailing empty, inactive): hidden.
    assert len(popup.controls) == 2 + 1


def test_build_popup_draws_viewport_as_a_background_block_behind_columns():
    layout = make_layout()
    a, b = FakeWindow("a"), FakeWindow("b")
    layout.add_client(a)
    layout.add_client(b)
    render(layout, [a, b])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    viewport = next(c for c in popup.controls if c.name == "row0_viewport")
    assert viewport.background == popup_config.viewport_color
    assert viewport.height == popup_config.screen_height
    # Drawn before the column controls, so it sits behind them.
    viewport_index = popup.controls.index(viewport)
    col_index = next(i for i, c in enumerate(popup.controls) if c.name == "row0_col0")
    assert viewport_index < col_index


def test_build_popup_viewport_is_always_exactly_one_screen_wide():
    """A row with a single 1/3-width window has far less content than
    one screen, but the real monitor still shows a full screen's worth
    of (mostly empty) space -- the viewport block must be sized to
    screen_width, not shrunk to fit the row's actual content."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.shrink_width()  # 1/3 preset
    render(layout, [a])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    screen_width = minimap_popup._content_width(layout, popup_config.screen_height)
    viewport = next(c for c in popup.controls if c.name == "row0_viewport")
    assert viewport.width == screen_width


def test_build_popup_disables_escape_close():
    """Escape closing the popup directly (bypassing show()'s own
    _close()) would leak the registered change listener and
    layout_change hook subscription -- see the comment on the
    PopupAbsoluteLayout(...) call in _build_popup."""
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])

    popup = ScrollingMinimapPopup()._build_popup(None, layout)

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

    popup = ScrollingMinimapPopup()._build_popup(None, layout)

    assert popup.keyboard_navigation is False


def test_build_popup_hides_the_trailing_empty_row_when_inactive():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    render(layout, [a])  # active_row_index == 0, row 1 is the trailing empty row

    popup = ScrollingMinimapPopup()._build_popup(None, layout)

    names = {c.name for c in popup.controls}
    assert not any(n.startswith("row1_") for n in names)


def test_build_popup_shows_only_a_viewport_block_for_an_active_empty_row():
    layout = make_layout()
    a = FakeWindow("a")
    layout.add_client(a)
    layout.active_row_index = 1
    render(layout, [a])

    popup_config = ScrollingMinimapPopup()
    popup = popup_config._build_popup(None, layout)

    names = {c.name for c in popup.controls}
    assert "row1_viewport" in names
    assert not any(n.startswith("row1_col") for n in names)
    viewport = next(c for c in popup.controls if c.name == "row1_viewport")
    screen_width = minimap_popup._content_width(layout, popup_config.screen_height)
    assert viewport.width == screen_width


def test_show_is_a_noop_on_a_non_scrolling_layout():
    """Can't easily fake a full qtile.current_screen.group.layout chain
    here without a live qtile instance -- this is exercised end-to-end
    only via manual Xephyr verification. This test just confirms .show()
    returns a callable LazyCall without raising."""
    show_minimap = ScrollingMinimapPopup().show()
    assert show_minimap is not None


def test_on_layout_change_is_the_same_bound_method_across_show_calls():
    """hook.subscribe/unsubscribe match by identity -- if show() is ever
    called more than once for the same instance (e.g. bound to two
    different triggers), a later _close() must be able to unsubscribe
    exactly what an earlier show() subscribed. Bound methods on the same
    instance compare equal across accesses, unlike a fresh closure
    defined inside show() would."""
    popup_config = ScrollingMinimapPopup()
    popup_config.show()
    first = popup_config._on_layout_change
    popup_config.show()
    second = popup_config._on_layout_change
    assert first == second
