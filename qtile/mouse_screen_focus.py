"""
Make screen focus follow the mouse pointer even over empty desktop
background. qtile's own `follow_mouse_focus` only refocuses a screen as a
side effect of the pointer entering an actual application window (see
`_Window.handle_EnterNotify` in the X11 backend) -- moving the pointer over
a gap, the bar, or empty desktop between windows does nothing, since there's
no such hook on the root window itself. So this polls pointer position
instead and compares it against each screen's bounds.
"""

from libqtile import qtile

POLL_INTERVAL = 0.15  # seconds


def _poll():
    x, y = qtile.core.get_mouse_position()
    screen = qtile.find_screen(x, y)
    if screen is not None and screen is not qtile.current_screen:
        qtile.focus_screen(screen.index, warp=False)
    qtile.call_later(POLL_INTERVAL, _poll)


def start_screen_follows_mouse():
    qtile.call_later(POLL_INTERVAL, _poll)
