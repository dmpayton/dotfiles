"""
Per-monitor kitty font sizing.

X11 has no per-output DPI, and the same three monitors get plugged in at
different positions/resolutions depending on location (root desk, office,
home). So instead of keying off screen index or resolution, each monitor
is identified by its EDID (a hash of the panel's own identity block via
`xrandr --props`), which stays the same regardless of which port/position
it's connected at.

Run `identify_monitor.py` at any location to print the hash for each
connected monitor and fill in EDID_FONT_SIZES below.

kitty's remote-control protocol (`kitty @`) is used instead of Alacritty's
IPC -- each kitty process gets its own control socket named after its own
PID (via the `{kitty_pid}` placeholder), so a specific window's font size
can be changed from outside without addressing ambiguity. Verified this
holds up under repeated rapid changes, unlike Alacritty's `alacritty msg
config`, which was observed to silently stop applying after enough runtime
IPC font-size changes on the same long-lived window.
"""

import hashlib
import os
import re
import subprocess

from libqtile import qtile
from libqtile.lazy import lazy

# EDID hash -> kitty font size (pts)
EDID_FONT_SIZES = {
    "a834e483e4f5": 13,  # laptop panel (eDP)
    "cb68f09f32d5": 11,  # AOC 27" 4k (root desk)
    "71e4267000f3": 11,  # LG 34" 2560x1080 ultrawide (root desk)
    # "REPLACE_ME": 12,   # office 24" HD monitor
    # "REPLACE_ME": 12,   # home monitor
}
DEFAULT_FONT_SIZE = 12

_CONNECTED_RE = re.compile(r"^(\S+) connected.*?(\d+)x(\d+)\+(\d+)\+(\d+)")


def _parse_xrandr_edids():
    """Return {(x, y): edid_hash} for connected, active outputs."""
    out = subprocess.run(["xrandr", "--props"], capture_output=True, text=True).stdout
    result = {}
    pos, edid_hex, in_edid = None, "", False

    def flush():
        if pos and edid_hex:
            result[pos] = hashlib.sha1(edid_hex.encode()).hexdigest()[:12]

    for line in out.splitlines():
        m = _CONNECTED_RE.match(line)
        if m:
            flush()
            pos, edid_hex, in_edid = (int(m.group(4)), int(m.group(5))), "", False
            continue
        if line.strip() == "EDID:":
            in_edid = True
            continue
        if in_edid:
            stripped = line.strip()
            if re.fullmatch(r"[0-9a-fA-F]+", stripped):
                edid_hex += stripped
            else:
                in_edid = False
    flush()
    return result


def font_size_for_screen(screen):
    edid_map = _parse_xrandr_edids()
    edid_hash = edid_map.get((screen.x, screen.y))
    return EDID_FONT_SIZES.get(edid_hash, DEFAULT_FONT_SIZE)


def _is_kitty(win):
    wm_class = win.get_wm_class() or ()
    return any("kitty" in c.lower() for c in wm_class)


def _kitty_socket_path(pid):
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return f"{runtime_dir}/kitty-{pid}.sock"


def rescale_kitty_in_group(group, screen):
    size = font_size_for_screen(screen)
    for win in group.windows:
        if _is_kitty(win):
            socket_path = _kitty_socket_path(win.get_pid())
            subprocess.Popen(
                ["kitty", "@", "--to", f"unix:{socket_path}", "set-font-size", str(size)]
            )


@lazy.function
def spawn_scaled_terminal(qtile):
    size = font_size_for_screen(qtile.current_screen)
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    qtile.spawn(
        "kitty -o allow_remote_control=yes "
        f"--listen-on unix:{runtime_dir}/kitty-{{kitty_pid}}.sock "
        f"-o font_size={size}"
    )


def rescale_all_screens(*_args):
    """Rescale every screen's current group. Hooked to qtile's `setgroup` event
    rather than wrapping specific keybindings, since a group can be reassigned
    to a screen through several different paths -- a group hotkey, clicking a
    group name in the bar's GroupBox widget, or a script -- and `setgroup`
    fires from Screen.set_group() itself regardless of which of those
    triggered it. This also naturally covers the swap case (Screen.set_group()
    exchanges two screens' groups when the target is already shown elsewhere)
    since both screens' final state is already in place by the time the hook
    fires."""
    for screen in qtile.screens:
        rescale_kitty_in_group(screen.group, screen)
