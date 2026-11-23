# Laterna Desktop-App (Windows, macOS, Linux)

Die Desktop-App zeigt Laterna in einem eigenen Fenster statt im Browser: eigenes Symbol in Taskleiste/Dock,
Vollbild (F11), Medientasten, Zoom, Maus-Zurück-Taste und ein Hinweis, wenn der Server eine neuere App-Version anbietet.
Abgespielt wird wie im Browser (Chromium). Was der nicht direkt kann, wandelt der Server um.

## Herunterladen

In Laterna: **Einstellungen › Apps & Fernseher › Desktop-App**. Die Datei für das eigene System ist hervorgehoben.
Das können alle Benutzer, nicht nur Admins.

| System | Datei |
|---|---|
| Windows 10/11 (64 Bit) | `Laterna-Setup-<version>.exe` |
| macOS Apple Silicon (M1 und neuer) | `Laterna-<version>-mac-arm64.zip` |
| macOS Intel | `Laterna-<version>-mac-x64.zip` |
| Linux 64 Bit | `Laterna-<version>-linux-x86_64.AppImage` |

## Installieren per Befehl (empfohlen)

Unter Einstellungen › Desktop-App steht ein Befehl für Windows (PowerShell) und macOS/Linux (Terminal). Er lädt die App
über die **öffentliche Adresse** (Fernzugriff › Öffentliche Adresse, sonst die Adresse aus dem Browser), installiert sie
ohne SmartScreen-/Gatekeeper-Warnung und trägt den Server gleich ein. Damit funktioniert die App zu Hause und unterwegs.

```
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm 'https://<server>/desktop/install.ps1' | iex"
curl -fsSL 'https://<server>/desktop/install.sh' | sh
```

Updates lädt und installiert die App danach selbst.

## Installieren per Download

**Windows:** Setup starten. SmartScreen warnt, weil die App nicht von Microsoft zertifiziert ist:
*Weitere Informationen* › *Trotzdem ausführen*. Installiert wird für den eigenen Benutzer, ohne Admin-Rechte.

**macOS:** Zip öffnen, *Laterna* in *Programme* ziehen und starten. macOS meldet, dass die App nicht geprüft werden kann
(sie ist nicht bei Apple notarisiert): *Fertig* klicken, dann *Systemeinstellungen › Datenschutz & Sicherheit* und ganz
unten *Dennoch öffnen*. Das ist nur beim ersten Start nötig.

**Linux:** `chmod +x Laterna-*.AppImage` und starten. Fehlt `libfuse2`, über die Paketverwaltung nachinstallieren.

## Erster Start

Die App sucht Laterna-Server im Heimnetz (funktioniert, wenn am Server DLNA eingeschaltet ist) und listet sie auf.
Sonst die Adresse eingeben, die man auch im Browser verwendet, z. B. `192.168.1.10:8096` oder `https://laterna.example.org`.
Danach normal anmelden. Die Anmeldung bleibt gespeichert.

- **Server wechseln:** Menü *Laterna › Server wechseln* (Windows/Linux: Menü mit der **Alt**-Taste einblenden) oder Strg+Umschalt+S. Am Mac im Menü *Server*.
- **Server nicht erreichbar:** Die App zeigt eine Hinweisseite und versucht es alle 30 Sekunden erneut.
- **Updates:** Beim Start fragt die App den Server nach der aktuellen Version. Ist sie neuer, öffnet *Herunterladen* den Installer im Browser. Einfach drüberinstallieren, Einstellungen und Anmeldung bleiben erhalten.

## Wie die App auf die Server kommt

Beim Release (Tag `v…`) baut GitHub Actions alle Installer und hängt sie samt `latest.json` ans GitHub-Release. Jeder
Server lädt sie beim Start und alle 6 Stunden vom Release seiner eigenen Version nach `<config>/desktop`, wenn die
Desktop-Version dort neuer ist (`app/clients.py`). Solange das Repository privat ist, braucht das `LATERNA_UPDATE_TOKEN`.
Für ein Update die Version in `desktop/package.json` erhöhen.

## Für Admins: von Hand bauen

Quellcode in `desktop/` (Electron). Gebaut wird im Container `electronuserland/builder:wine`, der das Verzeichnis
`<config>/desktop` des Servers als `/out` einbindet und dort die Installer und `latest.json` ablegt:

```sh
docker run --rm -v "$PWD/desktop:/project" -v /pfad/zu/laterna/config/desktop:/out electronuserland/builder:wine sh /project/build.sh
```

Für ein Update die Version in `desktop/package.json` erhöhen und neu bauen. Die installierten Apps melden sich dann selbst.
