import os
import re
import subprocess
import time

from libqtile import bar, hook, layout, qtile
from libqtile.config import Click, Drag, Group, Key, Match, Screen
from libqtile.lazy import lazy

from qtile_extras import widget
from qtile_extras.widget.groupbox2 import GroupBoxRule

from qconfig.popups.calendar import CalendarPopup
from qconfig.helpers.kitty_scaling import rescale_all_screens, spawn_scaled_terminal
from qconfig.popups.layout_help import LayoutHelpPopup
from qconfig.popups.scrolling_minimap import ScrollingMinimapPopup
from qconfig.helpers.mouse_screen_focus import start_screen_follows_mouse
from qconfig.helpers.screen_locks import (
    enforce_screen_locks, load_screen_locks, make_lock_rule, next_group_skip_locked,
    prev_group_skip_locked, toggle_screen_lock,
)
from qconfig.helpers.screens import move_window_to_next_screen, move_window_to_prev_screen
from qconfig.helpers.scrolling_state import load_and_apply_scrolling_state, save_scrolling_state
from qconfig.scrolling import Scrolling
from qconfig.widgets.claude_usage import ClaudeUsage
from qconfig.widgets.minimized_windows import MinimizedWindows
from qconfig.helpers.sticky import toggle_sticky_windows
from qconfig.variables import *

#
# POPUPS
#

calendar_popup = CalendarPopup(
    month_color=theme['urgent'], today_color=theme['urgent'],
    weekend_color=theme['accent'], weekday_color=theme['foreground'],
    foreground=theme['foreground'], background=theme['background'],
    alt_background=theme['alt_background'], border=theme['accent'],
)
scrolling_minimap_popup = ScrollingMinimapPopup(
    focused_color=theme['foreground'], row_focus_color=theme['accent'],
    unfocused_color=theme['disabled'], viewport_color=theme['urgent'] + 'af',
    background=theme['background'], border=theme['accent'],
)
layout_help_popup = LayoutHelpPopup(
    foreground=theme['foreground'], background=theme['background'], accent=theme['accent'],
)

#
# HOOKS & FUNCTIONS
#

@hook.subscribe.startup_once
def autostart():
    subprocess.Popen([os.path.expanduser(autostart_file)])
    subprocess.Popen(['betterlockscreen', '-u', os.path.expanduser(wallpaper_file), '--fx', 'dimpixel', '--dim', '60'])


hook.subscribe.setgroup(rescale_all_screens)
hook.subscribe.setgroup(enforce_screen_locks)


@hook.subscribe.startup
def _start_screen_follows_mouse():
    start_screen_follows_mouse()


@hook.subscribe.startup
def _load_screen_locks():
    load_screen_locks()


hook.subscribe.restart(save_scrolling_state)


@hook.subscribe.client_managed
def _size_quick_look(window):
    '''
        Open sushi (Thunar's Space-to-preview) at a fixed fraction of the
        screen, centered, instead of whatever size it picks for the file.
    '''
    if 'org.gnome.NautilusPreviewer' not in (window.get_wm_class() or []):
        return
    screen = window.group.screen if window.group else qtile.current_screen
    width, height = int(screen.width * 0.6), int(screen.height * 0.7)
    window.place(
        screen.x + (screen.width - width) // 2,
        screen.y + (screen.height - height) // 2,
        width, height, window.borderwidth, window.bordercolor,
    )


@hook.subscribe.startup
def _load_scrolling_state():
    load_and_apply_scrolling_state()


@lazy.function
def adjust_brightness(qtile, direction):
    '''
        Adjust the brightness by 10% in 1% increments for a nice fade.
    '''
    amount = '+1%' if direction == 1 else '1%-'
    for x in range(10):
        for device in ['amdgpu_bl1']:
            subprocess.run(f'brightnessctl -d {device} set {amount}', shell=True)


#
# DEFAULTS
#

bar_defaults = dict(
    size=bar_size,
    background=bar_background_color + format(int(bar_background_opacity * 255), '02x'),
    border_color=bar_border_color,
    border_width=[0, 0, 1, 0],
    margin=[bar_top_margin, bar_right_margin, bar_bottom_margin - layouts_margin, bar_left_margin],
    opacity=bar_global_opacity
)

layout_defaults = dict(
    border_width=layouts_border_width,
    margin=layouts_margin,
    border_focus=layouts_border_focus_color,
    border_normal=layouts_border_color,
    border_on_single=layouts_border_on_single
)

screen_defaults = dict(
    wallpaper=os.path.expanduser(wallpaper_file),
    wallpaper_mode=wallpaper_mode,
)

widget_background = {
    'colour': widget_background_color + format(int(widget_background_opacity * 255), '02x'),
    'radius': widget_background_radius,
    'filled': True,
    'padding_y': widget_background_y_padding,
    'padding_x': widget_background_x_padding,
    'group': True,
}

widget_defaults = dict(
    font=bar_font,
    foreground=bar_foreground_color,
    fontsize=bar_font_size,
    padding=widget_padding,
)

extension_defaults = widget_defaults.copy()


class Widget(object):
    ''' Container for individual widget style options '''

    clock = dict(
        format='%a %d %b %I:%M %p',
        padding=15,
        decorations=[widget.decorations.RectDecoration(**widget_background)],
        mouse_callbacks={
            'Button1': calendar_popup.show()
        },
    )

    minimized_windows = dict(
        padding=15,
        foreground=theme['foreground'],
        decorations=[widget.decorations.RectDecoration(**widget_background)],
        menu_config=dict(
            background=widget_background_color,
            highlight=bar_background_color,
            row_height=14,
        ),
    )

    graph = dict(
        background=bar_background_color,
        border_width=0,
        # border_color='#000000',
        line_width=2,
        margin_x=5,
        margin_y=10,
        type='linefill',
        width=75,
    )

    claude_usage = dict(
        width=75,
        fill_color=theme['foreground'],
        warn_color=theme['urgent'],
        critical_color=theme['accent'],
        track_color=widget_background_color,
        tooltip_font=bar_font,
        tooltip_fontsize=14,
        tooltip_background=widget_background_color,
        tooltip_color=bar_foreground_color,
    )

    groupbox = dict(
        invert_mouse_wheel=True,
        rules=[
            # locked groups get a border regardless of screen/focus state
            make_lock_rule(theme.get('locked', theme['foreground'])),

            # NB: qtile_extras' GroupBoxRule._match() never actually checks the
            # `urgent` condition (a bug), so this is matched via `func` instead
            GroupBoxRule(line_colour=theme['urgent'], line_width=3).when(func=lambda rule, box: box.urgent),
            GroupBoxRule(line_colour=theme['accent'], line_width=3).when(screen=GroupBoxRule.SCREEN_THIS),
            GroupBoxRule(line_colour=theme['disabled'], line_width=3).when(screen=GroupBoxRule.SCREEN_OTHER),

            GroupBoxRule(text_colour=theme['foreground']).when(occupied=True),
            GroupBoxRule(text_colour=theme['accent']).when(occupied=False),
        ],
    )

    sep = dict(
        foreground=theme['disabled'],
        height_percent=100,
        padding=10,
    )

    systray = dict(
        icon_size=20,
        padding=5,
    )

#
# KEYBINDINGS
#

keys = [
    # Window Manager Controls
    Key([mod, 'control'], 'r', lazy.restart()),
    Key([mod, 'control', 'shift'], 'q', lazy.shutdown()),
    Key([mod, 'control'], 'q', lazy.spawn(cmd_lock)),

    # Window Controls
    Key([mod], 'w', lazy.window.kill()),
    Key([mod], 'f', lazy.window.toggle_floating()),
    Key([mod, 'shift'], 'f', lazy.window.toggle_fullscreen()),

    # Move window within current layout's stack
    Key([mod, 'shift'], 'Up', lazy.layout.shuffle_up()),
    Key([mod, 'shift'], 'Down', lazy.layout.shuffle_down()),

    # Switch groups (skips over a group locked to a different screen)
    Key([mod], 'Left', prev_group_skip_locked()),
    Key([mod], 'Right', next_group_skip_locked()),

    # Cycle layouts
    Key([mod], 'Up', lazy.next_layout()),
    Key([mod], 'Down', lazy.prev_layout()),

    # Change window focus
    Key([mod], 'Tab', lazy.layout.next()),
    Key([mod, 'shift'], 'Tab', lazy.layout.previous()),

    # Scrolling: move focus between columns/rows
    Key([mod], 'h', lazy.layout.left()),
    Key([mod], 'l', lazy.layout.right()),
    Key([mod], 'j', lazy.layout.down()),
    Key([mod], 'k', lazy.layout.up()),

    # Scrolling: move focused window to the row above/below
    Key([mod, 'shift'], 'j', lazy.layout.move_down()),
    Key([mod, 'shift'], 'k', lazy.layout.move_up()),

    # Scrolling: reset focused column to its default width
    Key([mod], '0', lazy.layout.reset_width()),

    # Scrolling: toggle centering the focused column instead of edge-aligning it
    Key([mod], 'c', lazy.layout.toggle_center_focus()),

    # Scrolling: move the focused column to the start/end of its row
    Key([mod, 'shift'], 'bracketleft', lazy.layout.move_to_start()),
    Key([mod, 'shift'], 'bracketright', lazy.layout.move_to_end()),

    # Scrolling: resize every column in the active row together
    Key([mod, 'control'], 'equal', lazy.layout.bulk_grow_width()),
    Key([mod, 'control'], 'minus', lazy.layout.bulk_shrink_width()),

    Key([mod, 'shift'], 's', toggle_sticky_windows()),
    Key([mod, 'shift'], 'l', toggle_screen_lock()),

    # Switch focus to other screens
    Key([mod, 'shift'], 'Left', lazy.prev_screen()),
    Key([mod, 'shift'], 'Right', lazy.next_screen()),

    # Move focused window to another screen
    Key([mod, 'control'], 'Left', move_window_to_prev_screen()),
    Key([mod, 'control'], 'Right', move_window_to_next_screen()),

    # Layout ratio / master-pane size (Tile, RatioTile)
    Key([mod], 'equal', lazy.layout.increase_ratio(), lazy.layout.grow_width()),
    Key([mod], 'minus', lazy.layout.decrease_ratio(), lazy.layout.shrink_width()),
    Key([mod, 'shift'], 'equal', lazy.layout.increase_nmaster()),
    Key([mod, 'shift'], 'minus', lazy.layout.decrease_nmaster()),
    Key([mod], 'n', lazy.layout.normalize()),

    # VerticalTile: blow up the focused pane / adjust its share
    Key([mod], 'm', lazy.layout.maximize()),
    Key([mod, 'control'], 'Up', lazy.layout.grow()),
    Key([mod, 'control'], 'Down', lazy.layout.shrink()),

    # Matrix: change column count
    Key([mod, 'control'], 'bracketright', lazy.layout.add()),
    Key([mod, 'control'], 'bracketleft', lazy.layout.delete()),

    # Tile, Scrolling: move focused window to the column on either side
    Key([mod], 'bracketleft', lazy.layout.shuffle_left()),
    Key([mod], 'bracketright', lazy.layout.shuffle_right()),

    # Screen Brightness
    Key([], 'XF86MonBrightnessUp', adjust_brightness(+1)),
    Key([], 'XF86MonBrightnessDown', adjust_brightness(-1)),

    # Volume Controls
    Key([], 'XF86AudioRaiseVolume', lazy.spawn('pactl set-sink-volume @DEFAULT_SINK@ +5%')),
    Key([], 'XF86AudioLowerVolume', lazy.spawn('pactl set-sink-volume @DEFAULT_SINK@ -5%')),
    Key([], 'XF86AudioMute', lazy.spawn('pactl set-sink-mute @DEFAULT_SINK@ toggle')),

    # Toggle Trackpad
    # Key([], 'XF86TouchpadToggle', lazy.spawn('xinput-toggle -r "TouchPad"')),

    # Toggle Touchscreen (GPD Pocket 4)
    Key([mod, 'control'], 't', lazy.spawn(os.path.expanduser('~/dev/dotfiles/gpd-pocket4/touch-toggle'))),

    # Display
    Key([mod, 'control'], 'p', lazy.spawn('autorandr --change --force')),

    # Application Launchers
    Key([mod], 'space', lazy.spawn(cmd_launcher)),
    Key([mod], 'e', lazy.spawn(cmd_file_manager)),
    Key([mod], 'Return', spawn_scaled_terminal()),
    Key([], 'Print', lazy.spawn(cmd_screenshot)),
]

#
# SCREENS
#

screens = [
    Screen(
        top=bar.Bar(widgets=[
            widget.GroupBox2(**Widget.groupbox),
            widget.WindowName(padding=15, decorations=[widget.decorations.RectDecoration(**widget_background)]),
            widget.modify(MinimizedWindows, **Widget.minimized_windows),

            widget.Spacer(length=5),

            widget.CPUGraph(graph_color='#FF5656', fill_color='#4B2A3F', **Widget.graph),
            widget.MemoryGraph(graph_color='#00FE81', fill_color='#0B544A', **Widget.graph),
            widget.SwapGraph(graph_color='#F2C03B', fill_color='#484438', **Widget.graph),
            widget.NetGraph(graph_color='#18BAEB', fill_color='#114364', interface='wlan0', **Widget.graph),
            widget.modify(ClaudeUsage, **Widget.claude_usage),

            widget.CurrentLayoutIcon(scale=.4, custom_icon_paths=[icons_dir]),
            widget.StatusNotifier(icon_theme='breeze-dark'),
            widget.Systray(**Widget.systray),

            widget.Spacer(length=5),

            widget.Clock(**Widget.clock),
        ], **bar_defaults),
        **screen_defaults
    ),
    Screen(
        top=bar.Bar(widgets=[
            widget.GroupBox2(**Widget.groupbox),
            widget.WindowName(padding=15, decorations=[widget.decorations.RectDecoration(**widget_background)]),
            widget.modify(MinimizedWindows, **Widget.minimized_windows),
            widget.CurrentLayoutIcon(scale=.4, custom_icon_paths=[icons_dir]),
            widget.Clock(**Widget.clock),
        ], **bar_defaults),
        **screen_defaults
    ),
    Screen(
        top=bar.Bar(widgets=[
            widget.GroupBox2(**Widget.groupbox),
            widget.WindowName(padding=15, decorations=[widget.decorations.RectDecoration(**widget_background)]),
            widget.modify(MinimizedWindows, **Widget.minimized_windows),
            widget.CurrentLayoutIcon(scale=.4, custom_icon_paths=[icons_dir]),
            widget.Clock(**Widget.clock),
        ], **bar_defaults),
        **screen_defaults
    ),
]

#
# LAYOUTS
#

layouts = (
    Scrolling(**layout_defaults),
    layout.Tile(ratio=0.5, shift_windows=True, **layout_defaults),
    layout.Max(**layout_defaults),
    layout.RatioTile(**layout_defaults),
    layout.Matrix(**layout_defaults),
    layout.VerticalTile(**layout_defaults),
    # layout.Stack(**layout_defaults),
    # layout.Zoomy(**layout_defaults),
)

floating_layout = layout.Floating(
    float_rules=[
        *layout.Floating.default_float_rules,
        Match(wm_class='org.gnome.NautilusPreviewer'),  # sushi quick look
    ],
    **layout_defaults
)


#
# GROUPS
#

group_setup = (
    ('', {  # fa-internet-explorer
        'layout': 'max',
        'matches': [Match(wm_class=re.compile(r"^(Navigator|firefox|Google\-chrome)$"))],
    }),
    ('', {  # fa-code
        'layout': 'max',
        'matches': [Match(wm_class=(
            'sublime_text', 'Sublime_text',
            'code', 'Code',
        ))],
    }),
    ('', {  # fa-terminal
        'layout': 'tile',
    }),
    ('', {  # fa-brain-circuit
        'layout': 'scrolling',
    }),
    ('', {  # fa-message-smile
        'layout': 'max',
        'matches': [Match(wm_class=(
            'discord', 'Discord',
            'legcord', 'Legcord',
            'slack', 'Slack',
            'signal', 'Signal',
            'microsoft teams - preview',
            'Microsoft Teams - Preview'
            'teams-for-linux',
            'Teams-for-linux'
        ))],
    }),
    ('', {  # fa-music
        'layout': 'max',
        'matches': [Match(wm_class=(
            'spotify', 'Spotify',
        ))],
    }),
    ('7', {}),  # fa-circle-7
    ('8', {}),  # fa-circle-8
    ('9', {}),  # fa-circle-9
)

groups = []
for idx, (label, config) in enumerate(group_setup):
    hotkey = str(idx + 1)
    config.setdefault('layout', 'tile')
    groups.append(Group(label, **config))

    # mod + hotkey = switch to group
    keys.append(Key([mod], hotkey, lazy.group[label].toscreen()))

    # mod + shift + hotkey = move focused window to group
    keys.append(Key([mod, 'shift'], hotkey, lazy.window.togroup(label)))

# mod+slash: show keybinding help for the active layout
keys.append(Key([mod], 'slash', layout_help_popup.show()))
keys.append(Key([mod], 'grave', scrolling_minimap_popup.show()))

#
# MOUSE
#

mouse = (
    Drag([mod], 'Button1',
        lazy.window.set_position_floating(),
        start=lazy.window.get_position()
    ),
    Drag([mod], 'Button3',
        lazy.window.set_size_floating(),
        start=lazy.window.get_size()
    ),
)

bring_front_click = 'floating_only'  # True raises tiled windows over kept-above floats
floats_kept_above = True
