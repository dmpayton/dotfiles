#!/bin/sh

xfsettingsd &
/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1 &
# picom &
dunst &
# cbatticon --critical-level 3 --command-critical-level "systemctl suspend" &
xfce4-power-manager &
nm-applet &
blueman-applet &
pasystray &
xfce4-clipman &
~/dev/dotfiles/gpd-pocket4/fp-unlock-watch &
~/dev/dotfiles/gpd-pocket4/autorotate &
# ryzenadj tray (gpdpocket4tweaks/power-control); its unit waits on
# graphical-session.target, which qtile never reaches, so start it here.
systemctl --user start power-control-app &

XCURSOR_SIZE=24 xsetroot -cursor_name left_ptr
