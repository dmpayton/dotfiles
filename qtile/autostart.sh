#!/bin/sh

xfsettingsd &
# picom &
dunst &
# cbatticon --critical-level 3 --command-critical-level "systemctl suspend" &
xfce4-power-manager &
nm-applet &
blueman-applet &
pasystray &
xfce4-clipman &

xsetroot -cursor_name left_ptr
