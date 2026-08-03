from __future__ import annotations

from libqtile.config import Key
from libqtile.configurable import Configurable
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText

MOD_DISPLAY = {'mod4': 'mod'}


def format_key_combo(modifiers: list[str], key: str) -> str:
    """Render a Key's modifiers + key as a human-readable combo string,
    e.g. (['mod4', 'shift'], 'j') -> 'mod+shift+j'."""
    parts = [MOD_DISPLAY.get(m, m) for m in modifiers] + [key]
    return '+'.join(parts)


def scan_layout_keys(keys: list[Key]) -> list[tuple[str, str]]:
    """Scan a list of Key objects for lazy.layout.X() calls (identified by
    their command-graph selector targeting the current layout) and return
    (human_key_combo, command_name) pairs."""
    pairs: list[tuple[str, str]] = []
    for k in keys:
        combo = format_key_combo(k.modifiers, k.key)
        for cmd in k.commands:
            if cmd.selectors == [('layout', None)]:
                pairs.append((combo, cmd.name))
    return pairs


COMMAND_CATEGORIES: dict[str, str] = {
    'left': 'Focus',
    'right': 'Focus',
    'up': 'Focus',
    'down': 'Focus',
    'next': 'Focus',
    'previous': 'Focus',
    'toggle_center_focus': 'Focus',

    'shuffle_left': 'Move / Reorder',
    'shuffle_right': 'Move / Reorder',
    'shuffle_up': 'Move / Reorder',
    'shuffle_down': 'Move / Reorder',
    'move_up': 'Move / Reorder',
    'move_down': 'Move / Reorder',
    'move_to_start': 'Move / Reorder',
    'move_to_end': 'Move / Reorder',

    'grow_width': 'Resize',
    'shrink_width': 'Resize',
    'reset_width': 'Resize',
    'grow': 'Resize',
    'shrink': 'Resize',
    'increase_ratio': 'Resize',
    'decrease_ratio': 'Resize',
    'increase_nmaster': 'Resize',
    'decrease_nmaster': 'Resize',
    'maximize': 'Resize',
    'normalize': 'Resize',
    'bulk_grow_width': 'Resize',
    'bulk_shrink_width': 'Resize',

    'add': 'Structure',
    'delete': 'Structure',
}

CATEGORY_ORDER = ['Focus', 'Move / Reorder', 'Resize', 'Structure', 'Other']


def _group_by_category(
    bindings: list[tuple[str, str]],
) -> list[tuple[str, list[tuple[str, str]]]]:
    """Group (combo, name) pairs by category, preserving each pair's
    original order within its category and CATEGORY_ORDER across
    categories. Categories with no bindings are omitted."""
    groups: dict[str, list[tuple[str, str]]] = {cat: [] for cat in CATEGORY_ORDER}
    for combo, name in bindings:
        category = COMMAND_CATEGORIES.get(name, 'Other')
        if category not in groups:
            category = 'Other'
        groups[category].append((combo, name))
    return [(cat, items) for cat, items in groups.items() if items]


class LayoutHelpPopup(Configurable):
    """Build and show the mod+slash layout-keybinding-help popup."""

    defaults = [
        ("row_height", 26, "Height of each row in the popup"),
        ("margin", 10, "Margin around the popup's edge"),
        ("popup_width", 420, "Width of the popup"),
        ("foreground", "#ffffff", "Text colour"),
        ("background", "#000000", "Popup background colour"),
        ("accent", "#ffff00", "Category header colour, popup border colour, and title hover colour"),
    ]

    def __init__(self, **config):
        Configurable.__init__(self, **config)
        self.add_defaults(LayoutHelpPopup.defaults)
        self._cache: dict[str, list[tuple[str, str]]] = {}
        self._popup: PopupGridLayout | None = None

    def _pairs(self, qtile) -> list[tuple[str, str]]:
        if 'pairs' not in self._cache:
            self._cache['pairs'] = scan_layout_keys(qtile.config.keys)
        return self._cache['pairs']

    def _build_popup(self, qtile, layout, bindings: list[tuple[str, str]]) -> PopupGridLayout:
        title = type(layout).__name__
        grouped = _group_by_category(bindings)

        controls = [
            PopupText(
                text=title,
                row=0, col=0,
                h_align='center',
                fontsize=14,
                foreground=self.foreground,
                # Force this control focusable so the popup grabs keyboard focus
                # (PopupGridLayout only wires up Escape/keyboard handling when it
                # has at least one focusable control) while keeping the focus
                # highlight invisible against the popup's own background.
                can_focus=True,
                highlight=self.background,
            ),
        ]

        row = 1
        if grouped:
            for category, items in grouped:
                controls.append(
                    PopupText(
                        text=category.upper(),
                        row=row, col=0,
                        h_align='left',
                        fontsize=11,
                        foreground=self.accent,
                    )
                )
                row += 1
                for combo, name in items:
                    controls.append(
                        PopupText(
                            text=f'{combo:<20}{name}',
                            row=row, col=0,
                            h_align='left',
                            fontsize=12,
                            font='monospace',
                            foreground=self.foreground,
                        )
                    )
                    row += 1
        else:
            controls.append(
                PopupText(
                    text='No layout-specific bindings.',
                    row=row, col=0,
                    h_align='center',
                    fontsize=12,
                    foreground=self.foreground,
                )
            )
            row += 1

        rows = row

        return PopupGridLayout(
            qtile,
            rows=rows,
            cols=1,
            width=self.popup_width,
            height=rows * self.row_height + 2 * self.margin,
            margin=self.margin,
            background=self.background,
            border=self.accent,
            border_width=2,
            controls=controls,
        )

    def show(self):
        """Build the mod+slash callback. Scans qtile.config.keys once
        (cached on this instance) and, on each call, filters by the
        active layout's supported commands, builds a fresh popup, and
        shows it -- or, if a popup from a previous call is still open,
        closes it instead (toggle behaviour)."""

        @lazy.function
        def _show(qtile):
            popup = self._popup
            if popup is not None and not popup._killed:
                popup.kill()
                self._popup = None
                return

            layout = qtile.current_screen.group.layout
            supported = set(layout.commands())
            bindings = [(combo, name) for combo, name in self._pairs(qtile) if name in supported]

            popup = self._build_popup(qtile, layout, bindings)
            self._popup = popup
            popup.show(centered=True)

        return _show()
