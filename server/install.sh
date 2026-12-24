#!/bin/bash
# =====================================================================
#  Set up the Print Bridge on the Mac.
#  Run in the Terminal:   cd ~/print-bridge/server && ./install.sh
#  Safe to run more than once.
# =====================================================================
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
LABEL="local.print-bridge"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

echo "== Checking prerequisites"
command -v brew >/dev/null || { echo "Homebrew is missing (https://brew.sh)"; exit 1; }
command -v uv   >/dev/null || { echo "uv is missing: brew install uv"; exit 1; }
[ -x /Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer ] || { echo "OrcaSlicer.app not found in /Applications"; exit 1; }
command -v mkcert >/dev/null || brew install mkcert

echo "== Address of the Mac in the home network"
IP="$(ipconfig getifaddr en0 || ipconfig getifaddr en1 || true)"
[ -n "$IP" ] || { echo "No IP address found (network on?)"; exit 1; }
HOST="$(scutil --get LocalHostName).local"
echo "   $IP  /  $HOST"

echo "== HTTPS certificate (local only, nothing goes to the internet)"
mkdir -p certs
# Optional extra host name for the certificate: PB_EXTRA_HOST=name.example bash install.sh
mkcert -cert-file certs/server.pem -key-file certs/server-key.pem \
       "$IP" "$HOST" ${PB_EXTRA_HOST:-} localhost 127.0.0.1 >/dev/null
CA="$(mkcert -CAROOT)/rootCA.pem"
cp "$CA" "$HOME/Desktop/Print-Bridge-Zertifikat.crt"
echo "   Certificate for the phone is on the desktop: Print-Bridge-Zertifikat.crt"

echo "== Settings"
if [ ! -f config.toml ]; then
  cp config.example.toml config.toml
  TOKEN="$(openssl rand -hex 16)"
  sed -i '' "s/CHANGE-ME/$TOKEN/" config.toml
  echo "   config.toml created – enter profile_dirs, delete the example printers (see README)"
fi
TOKEN="$(grep -E '^token' config.toml | sed -E 's/.*"(.*)".*/\1/')"

echo "== Python environment (uv)"
uv sync --quiet

echo "== Background service (starts at every login)"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$DIR/.venv/bin/python</string>
    <string>$DIR/slicer_server.py</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/tmp/print-bridge.log</string>
  <key>StandardErrorPath</key><string>/tmp/print-bridge.log</string>
</dict>
</plist>
PL
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null && sleep 5 || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo
echo "=================================================================="
echo " Done. Enter in the Print Bridge app:"
echo "   Address:    https://$IP:8443"
echo "   Token:      $TOKEN"
echo
echo " Test all printers:     .venv/bin/python slicer_server.py --test"
echo " Log:                  tail -50 /tmp/print-bridge.log"
echo "=================================================================="
