# Print Bridge – selbstgebautes „EasyPrint“ auf dem Mac

Das Handy (App **Print Bridge**) schickt das Modell an den Mac. Dort slict
OrcaSlicer über die Kommandozeile, und auf Knopfdruck geht der G-Code direkt an
den Drucker (PrusaLink bzw. Moonraker). Alles bleibt im Heimnetz, auf der
FRITZ!Box wird **kein Port** freigegeben. Von unterwegs vorher WireGuard einschalten.

## Einrichtung auf dem Mac (einmalig)

```bash
cd ~
git clone https://github.com/Koffeekooker/print-bridge.git
cd print-bridge/server
./install.sh
```

Danach `config.toml` öffnen und die Adressen und PrusaLink-Schlüssel der Drucker
eintragen. Dann den Dienst neu starten und alles testen:

```bash
launchctl kickstart -k gui/$(id -u)/local.print-bridge
.venv/bin/python slicer_server.py --test
```

Der Test slict einen 20-mm-Würfel auf jedem Drucker (hochgeladen wird dabei nichts).

## Zertifikat aufs Handy (einmalig)

`install.sh` legt **Print-Bridge-Zertifikat.crt** auf den Schreibtisch.

1. Datei aufs Handy bringen (z. B. per Mail an dich selbst oder Google Drive).
2. Samsung: Einstellungen → Sicherheit und Datenschutz → Weitere Sicherheitseinstellungen →
   Vom Gerätespeicher installieren → **CA-Zertifikat** → Datei wählen.
3. Chrome einmal ganz schließen und neu öffnen.

Das Zertifikat gilt nur für deinen Mac. Wer es nicht hat, sieht eine Warnung –
mehr nicht.

## In der App

Modell öffnen → **🖨️ Slicen** → ⚙ Verbindung → Adresse `https://<IP des Macs>:8443` und den
Schlüssel eingeben (zeigt `install.sh` am Ende an). Chrome fragt beim ersten Mal,
ob die Seite auf Geräte im lokalen Netzwerk zugreifen darf → **Zulassen**.

**Am Mac slicen:** `POST /api/slice` bekommt neben Drucker, Prozess- und Filamentprofil die
Einstellungen vom Handy als `sets` (JSON-Liste `key=value`, dieselben wie für den Mini-Slicer,
z. B. `top_shell_layers=2`). Mit Änderungen schreibt der Dienst ein vollständiges Prozess- bzw.
Filamentprofil (Eltern und `include`-Vorlagen aufgelöst), weil Orca 2.5.3 Elternprofile nur im
eigenen Ordner `system` findet (sonst Fehler 251). Nur bekannte Schlüssel werden angenommen. Orca ohne Oberfläche schreibt keine Vorschaubilder fürs Druckerdisplay; die App rendert sie (Größen aus `/api/info`, `thumbnails` je Drucker) und schickt sie als `thumbs` mit, `thumbnails.py` kodiert sie wie Orca (QOI/PNG) und setzt sie hinter den Kopf des G-Codes.

**Hier slicen** (Mini-Slicer auf dem Handy): Zum Senden schickt die App den fertigen G-Code an
`POST /api/gcode`; der Dienst prüft, ob er für das Druckerprofil dieses Druckers gesliced wurde
(`printer_settings_id` im G-Code), legt ihn als Job ab und lädt ihn wie gewohnt hoch.

**PrusaLink-Anmeldung:** `password` (Benutzer fest `maker`, HTTP Digest) wie am Drucker unter
Einstellungen → Netzwerk → PrusaLink angezeigt; `api_key` nur für ältere Firmware ohne Passwort.

**Orca 2.5.3:** Die mitgelieferten Systemprofile liegen nur noch gepackt vor (`.opc`). Dann in
`config.toml` unter `[server]` die JSON-Profile desselben Orca-Tags eintragen, z. B.
`profile_dirs = ["~/Projekte/orca-2.5.3/resources/profiles"]` (darin müssen die Hersteller-Ordner
aller eingetragenen Drucker und `OrcaFilamentLibrary` liegen).

## Nützliches

| Aufgabe | Befehl |
|---|---|
| Protokoll | `tail -50 /tmp/print-bridge.log` |
| Neu starten | `launchctl kickstart -k gui/$(id -u)/local.print-bridge` |
| Aktualisieren | `cd ~/print-bridge && git pull && cd server && ./install.sh` |
| Stoppen | `launchctl bootout gui/$(id -u)/local.print-bridge` |
| Letzter Orca-Aufruf | `~/Library/Caches/print-bridge/<job>/command.txt` und `orca.log` |

Neue Profile in Orca gespeichert? Den Dienst neu starten, dann sind sie da.
Slice-Ergebnisse werden nach 24 Stunden automatisch gelöscht.
