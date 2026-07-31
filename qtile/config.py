import os
import re
import subprocess
import time

from libqtile import bar, hook, layout, qtile
from libqtile.config import Click, Drag, Group, Key, Match, Screen
from libqtile.lazy import lazy

from qtile_extras import widget
from qtile_extras.widget.groupbox2 import GroupBoxRule

from kitty_scaling import rescale_all_screens, spawn_scaled_terminal
from mouse_screen_focus import start_screen_follows_mouse
from screen_locks import enforce_screen_locks, load_screen_locks, make_lock_rule, toggle_screen_lock
from screens import move_window_to_next_screen, move_window_to_prev_screen
from scrolling import ScrollingRows
from sticky import toggle_sticky_windows
from variables import *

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
            'Button1': lambda: os.system('notify-cal.py')
        },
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

    # Switch groups
    Key([mod], 'Left', lazy.screen.prev_group()),
    Key([mod], 'Right', lazy.screen.next_group()),

    # Cycle layouts
    Key([mod], 'Up', lazy.next_layout()),
    Key([mod], 'Down', lazy.prev_layout()),

    # Change window focus
    Key([mod], 'Tab', lazy.layout.next()),
    Key([mod, 'shift'], 'Tab', lazy.layout.previous()),

    # ScrollingRows: move focus between columns/rows
    Key([mod], 'h', lazy.layout.left()),
    Key([mod], 'l', lazy.layout.right()),
    Key([mod], 'j', lazy.layout.down()),
    Key([mod], 'k', lazy.layout.up()),

    # ScrollingRows: move focused window to the row above/below
    Key([mod, 'shift'], 'j', lazy.layout.move_down()),
    Key([mod, 'shift'], 'k', lazy.layout.move_up()),

    # ScrollingRows: reset focused column to its default width
    Key([mod], '0', lazy.layout.reset_width()),

    Key([mod, 'shift'], 's', toggle_sticky_windows()),
    Key([mod, 'shift'], 'l', toggle_screen_lock()),

    # Switch focus to other screens
    Key([mod, 'shift'], 'Left', lazy.prev_screen()),
    Key([mod, 'shift'], 'Right', lazy.next_screen()),

    # Move focused window to another screen
    Key([mod, 'control'], 'Left', move_window_to_prev_screen()),
    Key([mod, 'control'], 'Right', move_window_to_next_screen()),

    # Layout ratio / master-pane size (Tile, RatioTile, MonadTall, MonadThreeCol)
    Key([mod], 'equal', lazy.layout.increase_ratio(), lazy.layout.grow_main(), lazy.layout.grow_width()),
    Key([mod], 'minus', lazy.layout.decrease_ratio(), lazy.layout.shrink_main(), lazy.layout.shrink_width()),
    Key([mod, 'shift'], 'equal', lazy.layout.increase_nmaster()),
    Key([mod, 'shift'], 'minus', lazy.layout.decrease_nmaster()),
    Key([mod], 'n', lazy.layout.normalize()),

    # VerticalTile, MonadTall, MonadThreeCol: blow up the focused pane / adjust its share
    Key([mod], 'm', lazy.layout.maximize()),
    Key([mod, 'control'], 'Up', lazy.layout.grow()),
    Key([mod, 'control'], 'Down', lazy.layout.shrink()),

    # Matrix: change column count / Columns: move the whole column left-right
    Key([mod, 'control'], 'bracketright', lazy.layout.add(), lazy.layout.swap_column_right()),
    Key([mod, 'control'], 'bracketleft', lazy.layout.delete(), lazy.layout.swap_column_left()),

    # Columns: move focused window to the column on either side
    Key([mod], 'bracketleft', lazy.layout.shuffle_left()),
    Key([mod], 'bracketright', lazy.layout.shuffle_right()),

    # Columns: toggle the focused column between split (all windows visible,
    # sharing the column's height) and stacked (one window shown at a time)
    Key([mod], 't', lazy.layout.toggle_split()),

    # MonadTall, MonadThreeCol: swap windows / mirror which side the master pane is on
    Key([mod, 'shift'], 'bracketleft', lazy.layout.swap_left()),
    Key([mod, 'shift'], 'bracketright', lazy.layout.swap_right()),
    Key([mod, 'shift'], 'm', lazy.layout.swap_main()),
    Key([mod, 'shift'], 'space', lazy.layout.flip()),

    # Screen Brightness
    Key([], 'XF86MonBrightnessUp', adjust_brightness(+1)),
    Key([], 'XF86MonBrightnessDown', adjust_brightness(-1)),

    # Volume Controls
    Key([], 'XF86AudioRaiseVolume', lazy.spawn('pactl set-sink-volume @DEFAULT_SINK@ +5%')),
    Key([], 'XF86AudioLowerVolume', lazy.spawn('pactl set-sink-volume @DEFAULT_SINK@ -5%')),
    Key([], 'XF86AudioMute', lazy.spawn('pactl set-sink-mute @DEFAULT_SINK@ toggle')),

    # Toggle Trackpad
    # Key([], 'XF86TouchpadToggle', lazy.spawn('xinput-toggle -r "TouchPad"')),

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

            widget.Spacer(length=5),

            widget.CPUGraph(graph_color='#FF5656', fill_color='#4B2A3F', **Widget.graph),
            widget.MemoryGraph(graph_color='#00FE81', fill_color='#0B544A', **Widget.graph),
            widget.SwapGraph(graph_color='#F2C03B', fill_color='#484438', **Widget.graph),
            widget.NetGraph(graph_color='#18BAEB', fill_color='#114364', interface='wlan0', **Widget.graph),

            widget.CurrentLayoutIcon(scale=.4),
            widget.StatusNotifier(),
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
            widget.CurrentLayoutIcon(scale=.4),
            widget.Clock(**Widget.clock),
        ], **bar_defaults),
        **screen_defaults
    ),
    Screen(
        top=bar.Bar(widgets=[
            widget.GroupBox2(**Widget.groupbox),
            widget.WindowName(padding=15, decorations=[widget.decorations.RectDecoration(**widget_background)]),
            widget.CurrentLayoutIcon(scale=.4),
            widget.Clock(**Widget.clock),
        ], **bar_defaults),
        **screen_defaults
    ),
]

#
# LAYOUTS
#

layouts = (
    ScrollingRows(**layout_defaults),
    layout.Tile(ratio=0.5, shift_windows=True, **layout_defaults),
    layout.Max(**layout_defaults),
    layout.RatioTile(**layout_defaults),
    layout.Matrix(**layout_defaults),
    layout.VerticalTile(**layout_defaults),
    layout.MonadTall(**layout_defaults),
    # ratio=1/3 + default main_centered=True gives three roughly-equal
    # columns for the brain-circuit group's usual 3 kitty windows
    layout.MonadThreeCol(ratio=1 / 3, **layout_defaults),
    layout.Columns(num_columns=3, fair=True, **layout_defaults),
    # layout.Stack(**layout_defaults),
    # layout.Zoomy(**layout_defaults),
)

floating_layout = layout.Floating(
    float_rules=[
        *layout.Floating.default_float_rules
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
        'layout': 'ratiotile',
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

bring_front_click = True
floats_kept_above = True
