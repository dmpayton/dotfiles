from libqtile.config import Key
from libqtile.lazy import lazy

from qconfig.popups import layout_help
from qconfig.popups.layout_help import LayoutHelpPopup, _group_by_category


class FakeLayout:
    def __init__(self, commands):
        self._commands = commands

    def commands(self):
        return self._commands


class ScrollingRowsStub(FakeLayout):
    pass


def test_format_key_combo_substitutes_mod4_with_mod():
    assert layout_help.format_key_combo(['mod4'], 'h') == 'mod+h'


def test_format_key_combo_preserves_other_modifiers():
    assert layout_help.format_key_combo(['mod4', 'shift'], 'j') == 'mod+shift+j'


def test_format_key_combo_no_modifiers():
    assert layout_help.format_key_combo([], 'space') == 'space'


def test_scan_layout_keys_extracts_layout_targeted_commands():
    keys = [
        Key(['mod4'], 'h', lazy.layout.left()),
        Key(['mod4'], 'w', lazy.window.kill()),
        Key(['mod4'], 'equal', lazy.layout.increase_ratio(), lazy.layout.grow_width()),
    ]
    pairs = layout_help.scan_layout_keys(keys)
    assert ('mod+h', 'left') in pairs
    assert ('mod+equal', 'increase_ratio') in pairs
    assert ('mod+equal', 'grow_width') in pairs
    assert not any(name == 'kill' for _combo, name in pairs)
    assert len(pairs) == 3


def test_scan_layout_keys_ignores_non_layout_lazy_calls():
    keys = [
        Key(['mod4'], 'Left', lazy.screen.prev_group()),
        Key(['mod4', 'control'], 'q', lazy.spawn('true')),
    ]
    assert layout_help.scan_layout_keys(keys) == []


def test_filtering_by_layout_commands_selects_relevant_bindings():
    keys = [
        Key(['mod4'], 'h', lazy.layout.left()),
        Key(['mod4'], 't', lazy.layout.toggle_split()),
    ]
    pairs = layout_help.scan_layout_keys(keys)
    supported = {'left', 'right', 'up', 'down'}
    filtered = [(combo, name) for combo, name in pairs if name in supported]
    assert filtered == [('mod+h', 'left')]


def test_build_popup_title_is_layout_class_name():
    layout = ScrollingRowsStub([])
    popup = LayoutHelpPopup()._build_popup(None, layout, [])
    assert popup.controls[0].text == 'ScrollingRowsStub'


def test_build_popup_row_count_for_populated_bindings():
    layout = ScrollingRowsStub(['left', 'right'])
    bindings = [('mod+h', 'left'), ('mod+l', 'right')]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    # title + one "Focus" category header + 2 bindings
    assert popup.rows == 4


def test_build_popup_empty_state_fallback():
    layout = ScrollingRowsStub([])
    popup = LayoutHelpPopup()._build_popup(None, layout, [])
    assert popup.rows == 2
    assert popup.controls[1].text == 'No layout-specific bindings.'


def test_build_popup_groups_bindings_by_category():
    layout = ScrollingRowsStub(['left', 'shuffle_left', 'grow_width'])
    bindings = [
        ('mod+shift+h', 'shuffle_left'),
        ('mod+equal', 'grow_width'),
        ('mod+h', 'left'),
    ]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == [
        'ScrollingRowsStub',
        'FOCUS',
        f'{"mod+h":<20}left',
        'MOVE / REORDER',
        f'{"mod+shift+h":<20}shuffle_left',
        'RESIZE',
        f'{"mod+equal":<20}grow_width',
    ]
    assert popup.rows == len(texts)


def test_build_popup_omits_empty_categories():
    layout = ScrollingRowsStub(['grow_width'])
    bindings = [('mod+equal', 'grow_width')]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == ['ScrollingRowsStub', 'RESIZE', f'{"mod+equal":<20}grow_width']
    assert 'FOCUS' not in texts
    assert 'MOVE / REORDER' not in texts


def test_build_popup_unmapped_command_falls_to_other():
    layout = ScrollingRowsStub(['some_future_command'])
    bindings = [('mod+z', 'some_future_command')]
    popup = LayoutHelpPopup()._build_popup(None, layout, bindings)
    texts = [c.text for c in popup.controls]
    assert texts == ['ScrollingRowsStub', 'OTHER', f'{"mod+z":<20}some_future_command']


def test_group_by_category_guards_against_invalid_category_value():
    """Verify that if a category value in COMMAND_CATEGORIES doesn't exist
    in CATEGORY_ORDER, it falls back to 'Other' rather than raising KeyError."""
    bindings = [('mod+x', 'test_cmd')]

    original_categories = layout_help.COMMAND_CATEGORIES.copy()
    try:
        layout_help.COMMAND_CATEGORIES['test_cmd'] = 'InvalidCategory'
        result = _group_by_category(bindings)
        assert len(result) == 1
        assert result[0][0] == 'Other'
        assert result[0][1] == [('mod+x', 'test_cmd')]
    finally:
        layout_help.COMMAND_CATEGORIES.clear()
        layout_help.COMMAND_CATEGORIES.update(original_categories)


def test_build_popup_uses_configured_colors_and_sizing():
    popup_config = LayoutHelpPopup(margin=20, row_height=30, popup_width=500, foreground='#123456')
    layout = ScrollingRowsStub([])
    popup = popup_config._build_popup(None, layout, [])
    assert popup.margin == 20
    assert popup.width == 500
    assert popup.height == popup.rows * 30 + 2 * 20
    assert popup.controls[0].foreground == '#123456'


class FakeConfig:
    def __init__(self, keys):
        self.keys = keys


class FakeQtile:
    def __init__(self, keys):
        self.config = FakeConfig(keys)


def test_pairs_reads_keys_from_qtile_config_not_a_module_import():
    keys = [Key(['mod4'], 'h', lazy.layout.left())]
    qtile = FakeQtile(keys)
    popup_config = LayoutHelpPopup()
    pairs = popup_config._pairs(qtile)
    assert ('mod+h', 'left') in pairs


def test_pairs_caches_after_first_call():
    keys = [Key(['mod4'], 'h', lazy.layout.left())]
    qtile = FakeQtile(keys)
    popup_config = LayoutHelpPopup()
    first = popup_config._pairs(qtile)
    # Mutate the source keys after caching -- cached result must not change.
    qtile.config.keys = []
    second = popup_config._pairs(qtile)
    assert first == second == [('mod+h', 'left')]
