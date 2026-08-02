"""
Lock a group to a specific screen: that screen will only ever show the
locked group, and the locked group will only ever be shown on any other
screen.

qtile has no built-in concept of this, and no "before group changes" hook
to veto a move -- so this works reactively off the `setgroup` hook (the
same one `kitty_scaling.rescale_all_screens` uses), which fires
unconditionally after `Screen.set_group()` regardless of what triggered it
(a group hotkey, a GroupBox click, anything else).

Enforcing just "screen X's group must be Y" is enough to also guarantee
"group Y must be on screen X": `Screen.set_group()` swaps the two screens'
groups when the target is already shown elsewhere (see libqtile/config.py),
so correcting screen X puts whatever it had onto the screen group Y had
been displaced to.

`make_lock_rule()` builds a qtile_extras GroupBox2 rule that draws a border
on a locked group's box -- pass it into that widget's `rules` list. It's
driven by an arbitrary predicate function (`_is_locked`) rather than any of
GroupBox2's built-in match conditions, and marked `.force_check()` since
locking/unlocking doesn't change any of the screen/focused/occupied/urgent
state GroupBox2 normally watches to decide whether to re-run rules.

Locks are also persisted to a small JSON file so they survive a restart
(`mod+ctrl+r`, a crash, a fresh login) rather than living only in the
in-memory dict of a process that qtile's `os.execv`-based restart replaces
outright. This is keyed by screen index, which is stable across a restart
(same monitors, same arrangement) but NOT across the different physical
locations this config runs at -- that's a different problem than what
locking was built for.
"""

import json
import os
import subprocess

from libqtile import hook, qtile
from libqtile.lazy import lazy

# screen index -> locked group name
locked_screens = {}

_MAX_RECONCILE_PASSES = 10
_STATE_FILE = os.path.expanduser("~/.cache/qtile/screen_locks.json")


def _save_screen_locks():
    os.makedirs(os.path.dirname(_STATE_FILE), exist_ok=True)
    with open(_STATE_FILE, "w") as f:
        json.dump(locked_screens, f)


def load_screen_locks():
    try:
        with open(_STATE_FILE) as f:
            saved = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return
    locked_screens.clear()
    locked_screens.update({int(index): group_name for index, group_name in saved.items()})
    enforce_screen_locks()
    hook.fire("setgroup")


@lazy.function
def toggle_screen_lock(qtile):
    screen = qtile.current_screen
    group = screen.group
    if screen.index in locked_screens:
        del locked_screens[screen.index]
        message = f"Screen {screen.index} unlocked"
    else:
        locked_screens[screen.index] = group.name
        message = f"Screen {screen.index} locked to group {group.label}"
    _save_screen_locks()
    hook.fire("setgroup")
    subprocess.Popen(["notify-send", "qtile", message])


def enforce_screen_locks(*_args):
    for _ in range(_MAX_RECONCILE_PASSES):
        for index, group_name in locked_screens.items():
            if index >= len(qtile.screens):
                continue
            screen = qtile.screens[index]
            if screen.group.name != group_name:
                group = qtile.groups_map.get(group_name)
                if group is not None:
                    screen.set_group(group)
                break
        else:
            return


def _is_locked(rule, box):
    if box.group.screen is None:
        return False
    return locked_screens.get(box.group.screen.index) == box.group.name


def make_lock_rule(colour):
    from qtile_extras.widget.groupbox2 import GroupBoxRule
    return GroupBoxRule(line_colour=colour, line_width=3).when(func=_is_locked).force_check()


def _cycle_group(qtile, direction):
    """
    Step to the next/previous group in `qtile.groups` order, same as
    `Screen.next_group`/`prev_group`, except a candidate locked to a
    different screen is skipped over rather than landing on it and having
    `enforce_screen_locks` immediately swap it back out.

    If the current screen is itself locked, do nothing -- any candidate
    would just get reverted anyway.
    """
    from libqtile.scratchpad import ScratchPad

    screen = qtile.current_screen
    if screen.index in locked_screens:
        return

    groups = qtile.groups
    count = len(groups)
    start = groups.index(screen.group)

    for step in range(1, count):
        candidate = groups[(start + direction * step) % count]
        if isinstance(candidate, ScratchPad):
            continue
        locked_elsewhere = any(
            group_name == candidate.name and index != screen.index
            for index, group_name in locked_screens.items()
            if index < len(qtile.screens)
        )
        if locked_elsewhere:
            continue
        screen.set_group(candidate)
        return


@lazy.function
def next_group_skip_locked(qtile):
    _cycle_group(qtile, 1)


@lazy.function
def prev_group_skip_locked(qtile):
    _cycle_group(qtile, -1)
