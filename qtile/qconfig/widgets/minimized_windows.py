"""
Bar widget showing how many windows are minimized on the group its bar's
screen is displaying. It takes no space when there are none; click it for
a menu that restores one window or all of them, in place.

Minimized windows are otherwise invisible in qtile (they keep their group
but are never drawn), so without this they are easy to lose entirely.
"""
from __future__ import annotations

from libqtile import hook
from libqtile.widget import base
from qtile_extras.popup.menu import PopupMenu, PopupMenuItem, PopupMenuSeparator

# Hooks after which the count may have changed. Minimizing and restoring
# both go through qtile's floating state, so float_change covers them.
HOOKS = (
    'float_change',
    'setgroup',
    'changegroup',
    'client_managed',
    'client_killed',
    'group_window_add',
    'group_window_remove',
)


def minimized_windows(group) -> list:
    if group is None:
        return []
    return [w for w in group.windows if getattr(w, 'minimized', False)]


def format_count(count: int, icon: str) -> str:
    return f'{icon} {count}' if count else ''


def window_label(window, max_length: int = 60) -> str:
    name = (window.name or '').strip()
    if not name:
        wm_class = window.get_wm_class() or []
        name = wm_class[-1] if wm_class else 'Untitled window'
    if len(name) > max_length:
        name = name[:max_length - 1].rstrip() + '…'
    return name


def restore(window) -> None:
    window.minimized = False
    if window.group is not None:
        window.group.focus(window)


class MinimizedWindows(base._TextBox):
    """Count of minimized windows on the current group; click to restore."""

    defaults = [
        ('icon', '', 'Glyph shown before the count'),
        ('max_title_length', 60, 'Window titles in the menu are cut to this many characters'),
        ('menu_width', 400, 'Width of the restore menu in pixels'),
        ('menu_config', {}, 'Extra PopupMenu / PopupMenuItem options (colours, font, ...)'),
    ]

    def __init__(self, **config):
        base._TextBox.__init__(self, '', **config)
        self.add_defaults(MinimizedWindows.defaults)
        self.add_callbacks({'Button1': self.show_menu})
        self.menu = None

    def _configure(self, qtile, bar):
        base._TextBox._configure(self, qtile, bar)
        for name in HOOKS:
            getattr(hook.subscribe, name)(self._on_change)
        self.refresh()

    def finalize(self):
        for name in HOOKS:
            getattr(hook.unsubscribe, name)(self._on_change)
        self._kill_menu()
        base._TextBox.finalize(self)

    def _on_change(self, *args, **kwargs):
        # Some hooks (client_killed, group_window_remove) fire before the
        # window has left its group, so count on the next loop iteration.
        self.qtile.call_soon(self.refresh)

    def current_minimized(self) -> list:
        screen = getattr(self.bar, 'screen', None)
        return minimized_windows(screen.group if screen else None)

    def refresh(self):
        if not self.configured:
            return
        text = format_count(len(self.current_minimized()), self.icon)
        if text != self.text:
            self.update(text)

    def _kill_menu(self):
        if self.menu is not None:
            self.menu.kill()
            self.menu = None

    def _restore(self, windows):
        self._kill_menu()
        for window in windows:
            restore(window)
        self.refresh()

    def show_menu(self):
        windows = self.current_minimized()
        if not windows:
            return
        self._kill_menu()

        config = {'fontsize': self.fontsize, 'font': self.font,
                  'foreground': self.foreground, **self.menu_config}
        items = [
            PopupMenuItem(
                text=window_label(w, self.max_title_length),
                mouse_callbacks={'Button1': lambda w=w: self._restore([w])},
                **config,
            )
            for w in windows
        ]
        if len(windows) > 1:
            items.append(PopupMenuSeparator(bar_size=1, can_focus=False, **config))
            items.append(PopupMenuItem(
                text='Restore all',
                mouse_callbacks={'Button1': lambda: self._restore(windows)},
                **config,
            ))

        self.menu = PopupMenu.generate(
            self.qtile, items, menu_width=self.menu_width, **config)
        # Right-align the menu under the widget, kept on screen.
        x = max(0, self.offsetx + self.length - self.menu_width)
        self.menu.show(x=x, y=0, relative_to=1, relative_to_bar=True, qtile=self.qtile)
