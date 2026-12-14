#!/bin/bash
# =====================================================================
#  Print Bridge auf dem Mac einrichten.
#  Aufruf im Terminal:   cd ~/print-bridge/server && ./install.sh
#  Kann gefahrlos mehrfach ausgeführt werden.
# =====================================================================
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
LABEL="local.print-bridge"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

echo "== Voraussetzungen prüfen"
command -v brew >/dev/null || { echo "Homebrew fehlt (https://brew.sh)"; exit 1; }
command -v uv   >/dev/null || { echo "uv fehlt:  brew install uv"; exit 1; }
[ -x /Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer ] || { echo "OrcaSlicer.app nicht in /Programme gefunden"; exit 1; }
command -v mkcert >/dev/null || brew install mkcert

echo "== Adresse des Macs im Heimnetz"
IP="$(ipconfig getifaddr en0 || ipconfig getifaddr en1 || true)"
[ -n "$IP" ] || { echo "Keine IP-Adresse gefunden (Netzwerk an?)"; exit 1; }
HOST="$(scutil --get LocalHostName).local"
echo "   $IP  /  $HOST"

echo "== HTTPS-Zertifikat (nur lokal, nichts geht ins Internet)"
mkdir -p certs
mkcert -cert-file certs/server.pem -key-file certs/server-key.pem \
       "$IP" "$HOST" mac-mini.fritz.box localhost 127.0.0.1 >/dev/null
CA="$(mkcert -CAROOT)/rootCA.pem"
cp "$CA" "$HOME/Desktop/Print-Bridge-Zertifikat.crt"
echo "   Zertifikat fürs Handy liegt auf dem Schreibtisch: Print-Bridge-Zertifikat.crt"

echo "== Einstellungen"
if [ ! -f config.toml ]; then
  cp config.example.toml config.toml
  TOKEN="$(openssl rand -hex 16)"
  sed -i '' "s/CHANGE-ME/$TOKEN/" config.toml
  echo "   config.toml angelegt – Drucker-Adressen und PrusaLink-Schlüssel eintragen!"
fi
TOKEN="$(grep -E '^token' config.toml | sed -E 's/.*"(.*)".*/\1/')"

echo "== Python-Umgebung (uv)"
uv sync --quiet

echo "== Hintergrund-Dienst (startet bei jeder Anmeldung)"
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
echo " Fertig. In der App Print Bridge eintragen:"
echo "   Adresse:    https://$IP:8443"
echo "   Schlüssel:  $TOKEN"
echo
echo " Test aller Drucker:   .venv/bin/python slicer_server.py --test"
echo " Protokoll:            tail -50 /tmp/print-bridge.log"
echo "=================================================================="
