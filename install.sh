#!/usr/bin/env bash
set -e

APP_DIR="$HOME/.local/share/lapcloud"
CFG_FILE="$HOME/.config/lapcloud.json"
PORT_FILE="$HOME/.config/lapcloud.port"
SERVICE="lapcloud"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RESET_LOGIN=0

for arg in "$@"; do
    case "$arg" in
        --reset) RESET_LOGIN=1 ;;
        --help|-h)
            echo "Usage: ./install.sh [--reset]"
            echo "  --reset   ask for a new username and password"
            exit 0
            ;;
    esac
done

say() { printf '%s\n' "$*"; }
fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }

if [ "$(id -u)" -eq 0 ]; then
    fail "Run this as your normal user, not as root. It asks for sudo when needed."
fi

[ -f "$HERE/lapcloud/server.py" ] || fail "lapcloud/server.py not found. Run install.sh from inside the LapCloud folder."

if command -v pacman >/dev/null 2>&1; then
    PM=pacman
    PKG_PY="python"; PKG_PIL="python-pillow"; PKG_AUDIO="libpulse"; PKG_FF="ffmpeg"
elif command -v apt-get >/dev/null 2>&1; then
    PM=apt
    PKG_PY="python3"; PKG_PIL="python3-pil"; PKG_AUDIO="pulseaudio-utils"; PKG_FF="ffmpeg"
elif command -v dnf >/dev/null 2>&1; then
    PM=dnf
    PKG_PY="python3"; PKG_PIL="python3-pillow"; PKG_AUDIO="pulseaudio-utils"; PKG_FF="ffmpeg-free"
else
    fail "Unsupported system. LapCloud installer supports Arch, Debian, Ubuntu, Mint and Fedora based systems."
fi

pkg_install() {
    case "$PM" in
        pacman) sudo pacman -S --needed --noconfirm "$@" ;;
        apt) sudo apt-get install -y "$@" ;;
        dnf) sudo dnf install -y "$@" ;;
    esac
}

say ""
say "LapCloud installer"
say "Developed by Tharindu Liyanage"
say "=============================="
say ""

say "Step 1 of 5: checking required packages"
if [ "$PM" = "apt" ]; then
    sudo apt-get update -y >/dev/null 2>&1 || true
fi
command -v python3 >/dev/null 2>&1 || pkg_install "$PKG_PY"
command -v openssl >/dev/null 2>&1 || pkg_install openssl
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || fail "Python 3.8 or newer is needed."
say "Python and OpenSSL are ready"

say ""
say "Step 2 of 5: installing optional features"
python3 -c "import PIL" 2>/dev/null || pkg_install "$PKG_PIL" >/dev/null 2>&1 || say "Skipped photo thumbnails ($PKG_PIL could not be installed)"
command -v xdotool >/dev/null 2>&1 || pkg_install xdotool >/dev/null 2>&1 || say "Skipped remote mouse and keyboard (xdotool)"
command -v scrot >/dev/null 2>&1 || pkg_install scrot >/dev/null 2>&1 || say "Skipped live screen (scrot)"
command -v parec >/dev/null 2>&1 || pkg_install "$PKG_AUDIO" >/dev/null 2>&1 || say "Skipped sound streaming ($PKG_AUDIO)"
command -v ffmpeg >/dev/null 2>&1 || pkg_install "$PKG_FF" >/dev/null 2>&1 || say "Skipped video thumbnails (ffmpeg)"
say "Optional features done"

say ""
say "Step 3 of 5: login details"
mkdir -p "$HOME/.config" "$HOME/LapCloud/shared"
chmod 700 "$HOME/.config"

if [ -f "$CFG_FILE" ] && [ "$RESET_LOGIN" -eq 0 ]; then
    say "Existing login found, keeping it. Use ./install.sh --reset to change it."
else
    WEB_USER="${LAPCLOUD_USER:-}"
    WEB_PASS="${LAPCLOUD_PASS:-}"
    if [ -z "$WEB_USER" ]; then
        read -r -p "Choose a username [admin]: " WEB_USER
        WEB_USER="${WEB_USER:-admin}"
    fi
    if [ -z "$WEB_PASS" ]; then
        while true; do
            read -r -s -p "Choose a password (6 characters or more): " WEB_PASS
            echo ""
            if [ "${#WEB_PASS}" -lt 6 ]; then
                say "Password is too short, try again."
                continue
            fi
            read -r -s -p "Type the password again: " WEB_PASS2
            echo ""
            [ "$WEB_PASS" = "$WEB_PASS2" ] && break
            say "Passwords did not match, try again."
        done
    fi
    LAPCLOUD_USER="$WEB_USER" LAPCLOUD_PASS="$WEB_PASS" python3 - <<'PY'
import os, json, secrets

path = os.path.expanduser("~/.config/lapcloud.json")
cfg = {
    "user": os.environ["LAPCLOUD_USER"],
    "pass": os.environ["LAPCLOUD_PASS"],
    "secret": secrets.token_hex(32),
    "port": 8080,
    "tls_port": 8443,
    "root": "~/LapCloud/shared",
}
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(cfg, f)
PY
    say "Login saved"
fi

say ""
say "Step 4 of 5: installing the server"
mkdir -p "$APP_DIR"
cp "$HERE/lapcloud/server.py" "$APP_DIR/server.py"
chmod 755 "$APP_DIR/server.py"
python3 -c "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())" "$APP_DIR/server.py" || fail "server.py does not run on this Python version."
say "Installed to $APP_DIR"

say ""
say "Step 5 of 5: starting LapCloud"
rm -f "$PORT_FILE"

if ! command -v systemctl >/dev/null 2>&1 || [ ! -d /run/systemd/system ]; then
    say "systemd was not found on this system."
    say "Start the server by hand with:"
    say "    python3 $APP_DIR/server.py"
    exit 0
fi

PY_BIN="$(command -v python3)"
sudo tee "/etc/systemd/system/$SERVICE.service" >/dev/null <<UNIT
[Unit]
Description=LapCloud personal cloud
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$(id -un)
Group=$(id -gn)
WorkingDirectory=$HOME
Environment=HOME=$HOME
Environment=XDG_RUNTIME_DIR=/run/user/$(id -u)
Environment=PYTHONUNBUFFERED=1
ExecStart=$PY_BIN $APP_DIR/server.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE.service" >/dev/null 2>&1
sudo systemctl restart "$SERVICE.service"

tries=0
while [ ! -f "$PORT_FILE" ] && [ "$tries" -lt 20 ]; do
    sleep 1
    tries=$((tries + 1))
done

if [ ! -f "$PORT_FILE" ]; then
    say ""
    say "The server did not start. Last log lines:"
    journalctl -u "$SERVICE.service" -n 25 --no-pager 2>/dev/null || true
    exit 1
fi

PORT="$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.config/lapcloud.port')))['port'])")"
TLS_PORT="$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/.config/lapcloud.port')))['tls'])")"

if command -v ufw >/dev/null 2>&1 && sudo ufw status 2>/dev/null | grep -q "Status: active"; then
    sudo ufw allow "$PORT/tcp" >/dev/null 2>&1 || true
    [ "$TLS_PORT" != "0" ] && sudo ufw allow "$TLS_PORT/tcp" >/dev/null 2>&1 || true
fi
if command -v firewall-cmd >/dev/null 2>&1 && sudo firewall-cmd --state >/dev/null 2>&1; then
    sudo firewall-cmd --permanent --add-port="$PORT/tcp" >/dev/null 2>&1 || true
    [ "$TLS_PORT" != "0" ] && sudo firewall-cmd --permanent --add-port="$TLS_PORT/tcp" >/dev/null 2>&1 || true
    sudo firewall-cmd --reload >/dev/null 2>&1 || true
fi

IPS="$(hostname -I 2>/dev/null || true)"
[ -n "$IPS" ] || IPS="$(ip -4 -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1)"

say ""
say "=============================="
say "LapCloud is running"
say "Service status: $(systemctl is-active $SERVICE.service)"
say "Shared folder: $HOME/LapCloud/shared"
say ""
for ip in $IPS; do
    say "Open on your phone or another PC:"
    say "    http://$ip:$PORT"
    [ "$TLS_PORT" != "0" ] && say "    https://$ip:$TLS_PORT  (needed to install as an app)"
    say ""
done
say "To install it like an app on your phone:"
say "    1. Open http://IP:$PORT/setup on the phone"
say "    2. Download and install the certificate"
say "    3. Open the https address and choose Install app"
say ""
say "Read the README for the full guide."
say "=============================="
