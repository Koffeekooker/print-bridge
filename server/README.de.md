# Orca-Server einrichten

[English version](README.md)

Der **Orca-Server** ist ein kleiner Dienst auf deinem Mac. Das Handy (App **Print Bridge**) schickt
ihm ein Modell, der Mac slict es mit OrcaSlicer, und mit einem Tipp geht der G-Code an den Drucker.
Alles bleibt im Heimnetz, am Router wird **kein Port** geöffnet.

**Brauchst du ihn überhaupt?** „Hier slicen“ läuft ganz ohne Server auf dem Handy. Den Server brauchst du,

- um G-Code vom Handy direkt an den Drucker zu senden,
- für Drucker, die das Handy nicht selbst slicen kann (z. B. Snapmaker U1).

## Was du brauchst

- einen Mac, der beim Drucken eingeschaltet ist (Windows und Linux gehen noch nicht)
- [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer/releases/tag/v2.5.3) **2.5.3** im Ordner „Programme“,
  einmal von Hand geöffnet
- einen Drucker mit PrusaLink (Prusa) oder Moonraker (Klipper) im selben Netz
- ein Android-Handy mit Chrome 133 oder neuer (iPhone und iPad sind nicht getestet)

Rechne mit etwa einer halben Stunde. Die Befehle gibst du im Programm **Terminal** ein.

## 1. Hilfsprogramme installieren

Homebrew installierst du nach der Anleitung auf [brew.sh](https://brew.sh/de/). Danach:

```bash
brew install git uv
```

## 2. Server und Druckerprofile laden

```bash
cd ~
git clone https://github.com/Koffeekooker/print-bridge.git
git clone --depth 1 --branch v2.5.3 --filter=blob:none --sparse https://github.com/SoftFever/OrcaSlicer.git orca-2.5.3
cd orca-2.5.3 && git sparse-checkout set resources/profiles
```

Der zweite Teil lädt nur die Druckerprofile von OrcaSlicer (etwa 120 MB). Er ist nötig, weil Orca 2.5.3
seine Profile verpackt mitliefert und der Server sie so nicht lesen kann.

## 3. Installieren

```bash
cd ~/print-bridge/server
./install.sh
```

Am Ende stehen **Adresse** und **Schlüssel (Token)** für die App. Beides brauchst du in Schritt 6.
Auf dem Schreibtisch liegt danach die Datei **Print-Bridge-Zertifikat.crt** für Schritt 5.

Fragt macOS, ob „python“ eingehende Verbindungen annehmen darf, wähle **Erlauben**.

## 4. Drucker eintragen

```bash
open -e config.toml
```

1. Im Abschnitt `[server]` das `#` vor `profile_dirs` entfernen, sodass dort steht:

   ```toml
   profile_dirs = ["~/orca-2.5.3/resources/profiles"]
   ```

2. Für jeden deiner Drucker einen Block `[[printer]]` ausfüllen. **Beispiele, die du nicht brauchst, löschen.**

   ```toml
   [[printer]]
   id       = "coreone"
   name     = "CORE One"
   machine  = "Prusa CORE One 0.4 nozzle"
   upload   = "prusalink"
   host     = "192.168.178.XX"
   password = "PRUSALINK-PASSWORT"
   ```

| Eintrag | Bedeutung |
|---|---|
| `id` | kurzer eigener Name ohne Leerzeichen, jeder nur einmal |
| `machine` | Name des Druckerprofils, **genau wie in Orca** |
| `upload` | `prusalink` (Prusa), `moonraker` (Klipper) oder `none` (nur slicen) |
| `host` | IP-Adresse des Druckers |
| `password` | Passwort von PrusaLink, am Drucker unter Einstellungen → Netzwerk → PrusaLink |
| `bed_type` | freiwillig: Druckplatte wie in Orca, z. B. `Textured PEI Plate` |

Namen für `machine`, die auch die App kennt:

| Drucker | `machine` |
|---|---|
| Prusa CORE One / One+ | `Prusa CORE One 0.4 nozzle` |
| Prusa CORE One L (HF) | `Prusa CORE One L HF 0.4 nozzle` |
| Prusa MINI | `Prusa MINI 0.4 nozzle` |
| Prusa MINI mit Input Shaper | `Prusa MINIIS 0.4 nozzle` |
| Prusa MK3S / MK3S+ | `Prusa MK3S 0.4 nozzle` |
| Prusa MK3.5 | `Prusa MK3.5 0.4 nozzle` |
| Prusa MK4 | `Prusa MK4 0.4 nozzle` |
| Prusa MK4S | `Prusa MK4S 0.4 nozzle` |
| Snapmaker U1 (nur am Server) | `Snapmaker U1 (0.4 nozzle)` |

Speichern, dann den Server neu starten und testen:

```bash
launchctl kickstart -k gui/$(id -u)/local.print-bridge
.venv/bin/python slicer_server.py --test
```

Der Test slict für jeden Drucker einen Würfel und sendet nichts. Bei jedem Drucker soll **OK** stehen.

## 5. Zertifikat am Handy installieren

Damit Chrome dem Server vertraut, braucht das Handy einmal das Zertifikat.

1. **Print-Bridge-Zertifikat.crt** aufs Handy bringen, z. B. per Kabel, Mail an dich selbst oder Cloud.
2. Samsung: Einstellungen → Sicherheit und Datenschutz → Weitere Sicherheitseinstellungen →
   Von Gerätespeicher installieren → **CA-Zertifikat** → Datei wählen. Bei anderen Handys in den
   Einstellungen nach „CA-Zertifikat“ suchen.
3. Chrome ganz schließen und neu öffnen.
4. Zum Prüfen in Chrome die Adresse aus Schritt 3 öffnen. Erscheint ohne Warnung ein kurzer Text mit
   `"ok":true`, ist alles richtig.

> **Wichtig:** Weitergeben darfst du nur diese Datei. Der zugehörige private Schlüssel `rootCA-key.pem`
> bleibt auf dem Mac. Wer ihn hat, könnte deinem Handy gefälschte Webseiten unterschieben.
> Installiere auch keine Zertifikate von anderen.

## 6. In der App verbinden

1. Modell öffnen → **Slicen** → **⚙ Verbindung**
2. Adresse (`https://<IP des Macs>:8443`) und Schlüssel eingeben → **Verbinden**
3. Fragt Chrome nach dem Zugriff auf Geräte im lokalen Netzwerk: **Zulassen**

Der Punkt neben „Orca-Server“ wird grün.

## Damit es dauerhaft läuft

- **Feste IP-Adresse:** Stell im Router ein, dass Mac und Drucker immer dieselbe Adresse bekommen. Das
  Zertifikat gilt nur für die Adresse des Macs. Hat sie sich geändert, `./install.sh` noch einmal
  ausführen und die neue Adresse in der App eintragen. Das Zertifikat am Handy bleibt gültig.
- **Ruhezustand:** Schläft der Mac, ist der Server nicht erreichbar.
- **Unterwegs:** Zuerst das VPN ins Heimnetz einschalten, z. B. WireGuard. Aus dem Internet
  antwortet der Server nicht.

## Wenn etwas nicht geht

| Problem | Lösung |
|---|---|
| „Orca-Server nicht erreichbar“ | Mac an? Handy im selben WLAN oder VPN an? Zertifikat installiert (Schritt 5, Punkt 4)? |
| „Falscher Schlüssel“ | Schlüssel aus `config.toml` (Zeile `token`) neu eingeben |
| „Druckerprofil … nicht gefunden“ | `profile_dirs` fehlt, oder `machine` ist nicht genau wie in Orca geschrieben |
| „Drucker nicht erreichbar“ | Drucker an? Stimmt `host`? |
| Senden an einen Prusa klappt nicht | Steckt ein USB-Stick im Drucker? Stimmt das Passwort von PrusaLink? |
| Dein Drucker fehlt in der App | Server nach dem Ändern der `config.toml` neu gestartet? |

## Nützliche Befehle

| Aufgabe | Befehl |
|---|---|
| Protokoll ansehen | `tail -50 /tmp/print-bridge.log` |
| Neu starten | `launchctl kickstart -k gui/$(id -u)/local.print-bridge` |
| Aktualisieren | `cd ~/print-bridge && git pull && cd server && ./install.sh` |
| Anhalten bis zur nächsten Anmeldung | `launchctl bootout gui/$(id -u)/local.print-bridge` |
| Ganz entfernen | erst anhalten, dann `rm ~/Library/LaunchAgents/local.print-bridge.plist` und den Ordner `~/print-bridge` löschen, am Handy das Zertifikat entfernen |

Neue eigene Profile in Orca erkennt der Server nach einem Neustart. Slice-Ergebnisse löscht er nach 24 Stunden.
Technische Einzelheiten zur Schnittstelle stehen in der [englischen Anleitung](README.md#technical-details).
