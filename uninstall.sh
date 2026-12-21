#!/usr/bin/env bash
set -e

SERVICE="cloudos"

if [ "$(id -u)" -eq 0 ]; then
    echo "Run this as your normal user, not as root." >&2
    exit 1
fi

echo "This removes the CloudOS service and program files."
echo "Your files inside ~/CloudOS/shared are never touched."
read -r -p "Continue? [y/N]: " ok
case "$ok" in
    y|Y|yes|YES) ;;
    *) echo "Cancelled."; exit 0 ;;
esac

if command -v systemctl >/dev/null 2>&1; then
    sudo systemctl stop "$SERVICE.service" 2>/dev/null || true
    sudo systemctl disable "$SERVICE.service" 2>/dev/null || true
    sudo rm -f "/etc/systemd/system/$SERVICE.service"
    sudo systemctl daemon-reload
fi

rm -rf "$HOME/.local/share/cloudos"
rm -rf "$HOME/.cache/cloudos_thumbs"
rm -f "$HOME/.config/cloudos.port" "$HOME/.config/cloudos_clip.txt"

read -r -p "Also delete your saved login and HTTPS certificates? [y/N]: " wipe
case "$wipe" in
    y|Y|yes|YES)
        rm -f "$HOME/.config/cloudos.json"
        rm -rf "$HOME/.config/cloudos_tls"
        ;;
esac

echo "CloudOS has been removed."
