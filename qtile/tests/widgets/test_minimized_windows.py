from qconfig.widgets import minimized_windows as mw


class FakeGroup:
    def __init__(self, windows=()):
        self.windows = list(windows)
        self.focused = None
        for w in self.windows:
            w.group = self

    def focus(self, window):
        self.focused = window


class FakeWindow:
    def __init__(self, name='', minimized=False, wm_class=None):
        self.name = name
        self.minimized = minimized
        self._wm_class = wm_class
        self.group = None

    def get_wm_class(self):
        return self._wm_class


def test_minimized_windows_only_returns_minimized_ones_in_order():
    a, b, c = FakeWindow('a', True), FakeWindow('b'), FakeWindow('c', True)
    assert mw.minimized_windows(FakeGroup([a, b, c])) == [a, c]


def test_minimized_windows_handles_no_group_and_empty_group():
    assert mw.minimized_windows(None) == []
    assert mw.minimized_windows(FakeGroup()) == []


def test_minimized_windows_ignores_windows_without_minimized_attribute():
    class Bare:
        pass
    group = FakeGroup()
    group.windows = [Bare()]
    assert mw.minimized_windows(group) == []


def test_format_count_hides_at_zero():
    assert mw.format_count(0, 'M') == ''
    assert mw.format_count(3, 'M') == 'M 3'


def test_window_label_uses_title():
    assert mw.window_label(FakeWindow('  Cyberpunk 2077  ')) == 'Cyberpunk 2077'


def test_window_label_falls_back_to_wm_class_then_placeholder():
    assert mw.window_label(FakeWindow('', wm_class=['steam_app_1', 'Steam_app_1'])) == 'Steam_app_1'
    assert mw.window_label(FakeWindow(None)) == 'Untitled window'


def test_window_label_truncates_long_titles():
    label = mw.window_label(FakeWindow('x' * 100), max_length=10)
    assert label == 'x' * 9 + '…'
    assert len(label) == 10


def test_restore_unminimizes_and_focuses_in_its_own_group():
    w = FakeWindow('a', minimized=True)
    group = FakeGroup([w])
    mw.restore(w)
    assert w.minimized is False
    assert group.focused is w
