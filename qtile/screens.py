"""
Screen-focus and move-window-to-screen helpers that scale to however many
screens are connected, rather than a fixed index. qtile's built-in
`to_screen(n)` and `Window.toscreen(index)` both require a hardcoded screen
index, which doesn't work here since screen count/order changes across
locations (root desk/office/home).
"""

from libqtile.lazy import lazy


def _adjacent_screen(qtile, direction):
    screens = qtile.screens
    current = screens.index(qtile.current_screen)
    return screens[(current + direction) % len(screens)]


@lazy.function
def move_window_to_next_screen(qtile):
    window = qtile.current_screen.group.current_window
    if window is not None:
        window.toscreen(_adjacent_screen(qtile, 1).index)


@lazy.function
def move_window_to_prev_screen(qtile):
    window = qtile.current_screen.group.current_window
    if window is not None:
        window.toscreen(_adjacent_screen(qtile, -1).index)
