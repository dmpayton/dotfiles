#!/usr/bin/env python3
"""
Run this at each location (root desk / office / home) to print each
connected monitor's EDID hash. Add the printed hashes to
EDID_FONT_SIZES in kitty_scaling.py.

Invoke from the qtile/ directory: python3 -m qconfig.helpers.identify_monitor
"""

from qconfig.helpers.kitty_scaling import _parse_xrandr_edids

if __name__ == "__main__":
    for pos, edid_hash in _parse_xrandr_edids().items():
        print(f"position={pos}: {edid_hash}")
