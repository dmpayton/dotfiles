from libqtile.config import Key
from libqtile.lazy import lazy

import layout_help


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
