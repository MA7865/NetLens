#!/usr/bin/env bash
# install_linux_shortcut.sh - adds "NetWatch" to your app menu (run once: ./install_linux_shortcut.sh)
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
chmod +x "$DIR/netwatch.sh"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/netwatch.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=NetWatch
Comment=See what your laptop sends, where, and who is tracking you
Exec="$DIR/netwatch.sh"
Path=$DIR
Icon=network-wireless
Terminal=true
Categories=Network;Monitor;
DESKTOP
chmod +x "$HOME/.local/share/applications/netwatch.desktop"
echo "Added NetWatch to your app menu. Search for 'NetWatch' to start it."
echo "A terminal window opens: type your password when sudo asks, and keep the window open."
