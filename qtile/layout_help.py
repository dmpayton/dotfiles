from __future__ import annotations

from libqtile.config import Key
from libqtile.lazy import lazy
from qtile_extras.popup.toolkit import PopupGridLayout, PopupText

from variables import theme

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


ROW_HEIGHT = 26
MARGIN = 10
POPUP_WIDTH = 420


def _build_popup(qtile, layout, bindings: list[tuple[str, str]]) -> PopupGridLayout:
    title = type(layout).__name__
    rows = 1 + max(len(bindings), 1)

    controls = [
        PopupText(
            text=title,
            row=0, col=0,
            h_align='center',
            fontsize=14,
            foreground=theme['foreground'],
            # Force this control focusable so the popup grabs keyboard focus
            # (PopupGridLayout only wires up Escape/keyboard handling when it
            # has at least one focusable control) while keeping the focus
            # highlight invisible against the popup's own background.
            can_focus=True,
            highlight=theme['background'],
        ),
    ]

    if bindings:
        for i, (combo, name) in enumerate(bindings, start=1):
            controls.append(
                PopupText(
                    text=f'{combo:<20}{name}',
                    row=i, col=0,
                    h_align='left',
                    fontsize=12,
                    font='monospace',
                    foreground=theme['foreground'],
                )
            )
    else:
        controls.append(
            PopupText(
                text='No layout-specific bindings.',
                row=1, col=0,
                h_align='center',
                fontsize=12,
                foreground=theme['foreground'],
            )
        )

    return PopupGridLayout(
        qtile,
        rows=rows,
        cols=1,
        width=POPUP_WIDTH,
        height=rows * ROW_HEIGHT + 2 * MARGIN,
        margin=MARGIN,
        background=theme['background'],
        border=theme['accent'],
        border_width=2,
        controls=controls,
    )


def make_show_layout_help(keys: list[Key]):
    """Build the mod+slash callback. Scans `keys` once (cached in this
    closure) and, on each call, filters by the active layout's supported
    commands, builds a fresh popup, and shows it -- or, if a popup from a
    previous call is still open, closes it instead (toggle behaviour)."""
    cache: dict[str, list[tuple[str, str]]] = {}
    state: dict[str, PopupGridLayout | None] = {'popup': None}

    def _pairs() -> list[tuple[str, str]]:
        if 'pairs' not in cache:
            cache['pairs'] = scan_layout_keys(keys)
        return cache['pairs']

    @lazy.function
    def show_layout_help(qtile):
        popup = state['popup']
        if popup is not None and not popup._killed:
            popup.kill()
            state['popup'] = None
            return

        layout = qtile.current_screen.group.layout
        supported = set(layout.commands())
        bindings = [(combo, name) for combo, name in _pairs() if name in supported]

        popup = _build_popup(qtile, layout, bindings)
        state['popup'] = popup
        popup.show(centered=True)

    return show_layout_help
