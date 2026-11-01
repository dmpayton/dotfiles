#!/bin/sh
# The GPD Pocket 4 panel is natively portrait: turn it landscape for the
# greeter, with the same scaling as the autorandr "laptop" profile. Other
# outputs keep X's defaults; autorandr takes over after login.
xrandr --output eDP --rotate right --scale 0.5714x0.5714
exit 0
