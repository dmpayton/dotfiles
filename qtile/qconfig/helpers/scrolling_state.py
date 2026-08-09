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
        # active_row_index is deliberately saved relative to the
        # *unfiltered* layout.rows (i.e. it may point past the end of
        # `rows` below, at a filtered-out empty row -- most commonly the
        # trailing empty row). The load side's fallback logic (see
        # `new_active_row_index is None` in load_and_apply_scrolling_state)
        # is what maps such an index onto the last surviving content row.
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


def load_and_apply_scrolling_state(*_args):
    try:
        with open(_STATE_FILE) as f:
            saved = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return

    for group_name, group_state in saved.items():
        group = qtile.groups_map.get(group_name)
        if group is None:
            continue
        layout = _find_scrolling_layout(group)
        if layout is None:
            continue

        rows = []
        new_active_row_index = None
        placed_windows = set()
        for i, row_state in enumerate(group_state["rows"]):
            row = Row()
            for col_state in row_state["columns"]:
                window = qtile.windows_map.get(col_state["wid"])
                if window is None:
                    continue
                # A saved wid can now belong to a different group (e.g. a
                # sticky window, or one moved via togroup between the save
                # and the restart) -- qtile.windows_map is global, not
                # scoped to this group, so confirm actual membership before
                # placing it here. Otherwise it silently consumes layout
                # space in a group it no longer belongs to.
                if window not in group.windows:
                    continue
                row.columns.append(Column(window, col_state["width_fraction"]))
                placed_windows.add(window)
            if not row.columns:
                continue
            row.active_index = max(0, min(row_state["active_index"], len(row.columns) - 1))
            if i == group_state["active_row_index"]:
                new_active_row_index = len(rows)
            rows.append(row)

        # Any currently-tiled window in this group that wasn't named in
        # the saved state (e.g. it was floating at save time and came
        # back tiled after restart, since qtile doesn't preserve float
        # state across a restart) would otherwise end up in group.windows
        # but in no Row -- Scrolling.configure() hides such a window
        # permanently, since _find_row returns None for it. Sweep for
        # those and append them as new columns so the rebuild is
        # non-lossy.
        for window in group.windows:
            if window in placed_windows:
                continue
            if getattr(window, "floating", False):
                continue
            if not rows:
                rows.append(Row())
            rows[-1].columns.append(Column(window, layout.default_width_fraction))

        if not rows:
            continue
        rows.append(Row())
        layout.rows = rows
        if new_active_row_index is None:
            # The originally-active row lost every one of its windows --
            # fall back to the last surviving content row.
            new_active_row_index = len(rows) - 2
        layout.active_row_index = max(0, min(new_active_row_index, len(rows) - 1))

        active_row = layout.rows[layout.active_row_index]
        focus_window = None
        if active_row.columns:
            focus_window = active_row.columns[active_row.active_index].window

        if focus_window is not None:
            group.focus(focus_window, warp=False)
        group.layout_all()
