"""
Persist the Scrolling layout's row/column structure -- which windows are
grouped into which row, their order, their widths, and which one is
focused -- across an in-session qtile restart (mod+ctrl+r).

qtile's own restart mechanism (os.execv-based; the WM process re-execs in
place, so the X server and every window survive untouched) restores which
group is on which screen and which layout type each group uses, but
nothing about a layout's own internal state. Scrolling would otherwise
lose its row/column arrangement on every restart, re-inserting each
surviving window in whatever order qtile happens to re-manage them in.

State is saved right before an intentional restart (hook.subscribe.restart
fires at the top of Qtile.restart(), before any teardown, so every group,
layout, and window is still alive) and reapplied at startup
(hook.subscribe.startup) -- the same save-to-JSON/load-at-startup shape
qconfig/helpers/screen_locks.py already uses for screen locks. Keyed by
group name and window ID (the raw X11 window ID, stable across a
mod+ctrl+r restart since the underlying X window is never destroyed).
"""

import json
import os

from libqtile import qtile

from qconfig.scrolling import Column, Row, Scrolling

_STATE_FILE = os.path.expanduser("~/.cache/qtile/scrolling_state.json")


def _find_scrolling_layout(group):
    for layout in group.layouts:
        if isinstance(layout, Scrolling):
            return layout
    return None


def save_scrolling_state(*_args):
    state = {}
    for group in qtile.groups:
        layout = _find_scrolling_layout(group)
        if layout is None:
            continue
        rows = [row for row in layout.rows if row.columns]
        state[group.name] = {
            "active_row_index": layout.active_row_index,
            "rows": [
                {
                    "active_index": row.active_index,
                    "columns": [
                        {"wid": col.window.wid, "width_fraction": col.width_fraction}
                        for col in row.columns
                    ],
                }
                for row in rows
            ],
        }
    os.makedirs(os.path.dirname(_STATE_FILE), exist_ok=True)
    with open(_STATE_FILE, "w") as f:
        json.dump(state, f)
