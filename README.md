# Laterna – selbst gebauter Medienserver

Ein schlanker, portabler Medienserver im Stil von Plex/Jellyfin: scannt Film- und Serienordner,
holt Metadaten von TMDB, spielt im Browser ab (Direct Play oder Live-Transcoding mit Hardware-
Beschleunigung) und merkt sich pro Benutzer den Fortschritt.

Läuft als einzelner Docker-Container auf **amd64 und arm64** (x86-Server, NAS, Raspberry Pi 4/5).
Keine externe Datenbank, keine Cloud-Anbindung, kein Konto nötig.

## Funktionen

- Bibliotheken für **Filme** und **Serien** (beliebig viele Pfade), automatischer Scan beim Start und alle N Stunden
- Dateinamen-Parser (`Titel (2019)`, `Titel.2019.1080p…`, `S01E02`, `2x01`, Staffel-Ordner)
- Metadaten/Poster/Backdrops von **TMDB** (optionaler API-Key), lokale `poster.jpg`/`fanart.jpg`/`.nfo` werden bevorzugt
- **Automatische Zuordnung** zum richtigen TMDB-Titel: Eine ID im Ordnernamen (`{tmdb-…}`, `{tvdb-…}`, `{imdb-…}`
  wie bei Plex/Jellyfin) oder die Zuordnung aus Sonarr/Radarr hat Vorrang. Sonst entscheidet die Suche nach Titel und Jahr.
  Ähnliche Kandidaten prüft Laterna am Ordnerinhalt nach: bei Filmen die Laufzeit, bei Serien die Staffeln, Folgenzahlen und Folgentitel.
  Falsche Treffer korrigiert ein regelmäßiger Abgleich mit Ordnernamen und Sonarr/Radarr von selbst.
  Manuelles Identifizieren bleibt für die seltenen Fälle, in denen das alles nicht reicht.
- **Direct Play** wenn der Browser das Format kann, sonst **Transcoding** als fragmentiertes MP4
- Hardware-Encoding automatisch erkannt: **VAAPI** (Intel/AMD), **NVENC** (NVIDIA), **QSV**, **V4L2** (Raspberry Pi), Fallback auf Software
- Qualitätsstufen Original/1080p/720p/480p/360p, Tonspur- und Untertitelwahl (Text-Untertitel als WebVTT, Bitmap-Untertitel werden eingebrannt), externe `.srt`
- Oberfläche im Plex-Stil: Seitenleiste mit Bibliotheken, Hero-Banner, Poster-Reihen, Hover-Play
- Ohne TMDB-Key dienen Standbilder aus dem Video als Poster (werden beim ersten Aufruf per ffmpeg erzeugt)
- Serien-Bibliotheken kommen auch ohne `S01E02`-Namen zurecht: Unterordner = Serie, Staffel aus Ordnernamen
  (`Season 2`, `Staffel 2`, `4 - Tom Baker`), Dateien ohne Nummer werden fortlaufend nummeriert, `1 of 6` wird zum Teil
- Mehrere Benutzer (Admin/Normal), Fortschritt, „Weiterschauen“, „Nächste Episoden“, Auto-Play der nächsten Folge
- **Haushalte:** Mehrere Haushalte auf einem Server, etwa für Familie und Freunde. Jedes Konto ohne Admin-Rechte führt
  seinen eigenen Haushalt mit eigenen Profilen, Altersfreigaben, PIN, Geräten, Fernsehern und Statistik. Weitere
  Mitglieder können Haushalts-Admin werden. Die Admins legen Haushalte an, benennen sie um und verschieben Konten
  und Profile dazwischen, Verlauf, Fortschritt, Bewertungen und Merkliste bleiben dabei erhalten.
- Benutzer-Einladung per E-Mail: Zugangsdaten werden gemailt, Passwort muss beim ersten Login geändert werden;
  „Zugangsdaten mailen“ setzt jederzeit ein neues Passwort und verschickt es
- **Eingebauter Mailserver** (nur Versand): Laterna stellt Mails per MX-Abfrage direkt beim Empfänger zu, optional
  DKIM-signiert; die Einstellungsseite prüft Port 25 und zeigt die nötigen SPF-/DKIM-DNS-Einträge. Alternativ ein
  externes SMTP-Konto
- Suche, Kapitel, Stream-Infos, Admin-Übersicht aktiver Wiedergaben
- **Apps:** TV-App für Samsung-Fernseher (Tizen), installiert direkt aus den Einstellungen, dazu eine Android-App für
  Handy, Tablet und Android TV / Google TV / Fire TV sowie Desktop-Apps für Windows, macOS und Linux.
  **Getestet sind die Fernseher-Apps bisher nur auf Samsung-TVs.** Auf Android TV, Google TV, Fire TV und Fernsehern
  anderer Hersteller sollte die App laufen, ausprobiert ist sie dort aber noch nicht.
- **Hörbücher** (Musik-Mediathek mit Option „Hörbuch-Modus“, automatisch beim Symbol „Buch“): Kapitel aus M4B-Dateien
  mit Sprung von Kapitel zu Kapitel, Abspieltempo 0,75–2×, Sleep-Timer (Minuten, Kapitelende, Ende des Teils),
  15 s zurück / 30 s vor, Fortschritt pro Benutzer auf dem Server („Weiterhören“ auf jedem Gerät und auf der Startseite)
- REST-API mit OpenAPI-Doku unter `/api/docs`, API-Key pro Benutzer (Header `X-Api-Key`) für z. B. Home Assistant
- Läuft als beliebiger Benutzer (`PUID`/`PGID` wie bei linuxserver.io), Healthcheck integriert
- **Netzwerkfreigaben** (SMB/CIFS und NFS) direkt in den Einstellungen einbinden, wie bei einem NAS-Mediaserver: Laterna
  mountet sie unter `/mnt/shares/<name>` und bindet sie nach jedem Start automatisch wieder ein

## Ersteinrichtung, Anmeldung und Mediatheken (ab 0.5)

- **Konto erstellen:** Beim ersten Start legt `/setup` den Administrator mit E-Mail-Adresse und Passwort an.
  Das Passwort braucht 10 Zeichen, Groß- und Kleinbuchstaben, eine Ziffer und ein Sonderzeichen. Eine Stärkeanzeige hilft dabei.
- **Google und Apple:** Die Anmeldung läuft über OpenID Connect. Eingerichtet wird sie unter Einstellungen › Anmeldung
  oder vorab per `LATERNA_GOOGLE_CLIENT_ID`/`_SECRET` bzw. `LATERNA_APPLE_CLIENT_ID`/`_TEAM_ID`/`_KEY_ID`/`_PRIVATE_KEY`.
  Die Weiterleitungs-URI lautet `<öffentliche Adresse>/auth/<google|apple>/callback`, beide Anbieter verlangen HTTPS.
  Angemeldet wird nur, wer als Benutzer mit derselben E-Mail existiert oder sein Konto selbst verknüpft hat.
- **Servereinrichtung (`/setup/server`):** Der Assistent fragt Name, Fernzugriff und Mediatheken ab und endet mit „Fertig“.
  Ohne Fernzugriff antwortet Laterna nur privaten Netzen, CGNAT/Tailscale eingeschlossen. `X-Forwarded-For` wird nur
  von Proxys im privaten Netz akzeptiert, deshalb startet uvicorn jetzt mit `--no-proxy-headers`.
- **Web-Einrichtung (`/setup/web`):** Jeder Benutzer wählt, welche Einträge in der Seitenleiste erscheinen, etwa Merkliste oder Mediatheken.
  Danach fragt Laterna einmalig, ob der Abspielverlauf für andere Benutzer sichtbar sein soll („Gesehen von …“).
- **Mediatheken:** Der Dialog hat die Schritte Typ, Ordner und Erweitert. Zur Wahl stehen Filme, Serien, Musik, Fotos und
  Andere Videos, jeweils mit mehreren Ordnern. Unter Erweitert lassen sich Scanner, Agent (TMDB oder lokal), Sichtbarkeit
  (Startseite und Suche, nur Suche, ausgeblendet), lokale Trailer vor Filmen, das Land der Altersfreigaben und die automatische Aktualisierung einstellen.
- **Musik:** Gliederung nach Künstler › Album › Titel aus den Tags. Der Player bleibt beim Seitenwechsel aktiv,
  Formate wie WMA, APE oder ALAC kommen als MP3-Transcode.
- **Fotos:** Die Ordneransicht arbeitet mit Vorschaubildern, Lightbox und Diashow. HEIC zeigt nur Safari an.
- **Datenbank:** Das Update auf 0.5 baut die Tabellen `libraries`/`items` um und legt vorher `laterna.db.bak-<Zeitstempel>` an.

## Layout & Design pro Profil (ab 0.62)

- Unter **Einstellungen › Mein Konto › Layout & Design** wählt jedes Profil sein Aussehen. Zur Wahl stehen **Laterna** (Standard, die bisherige Ansicht) sowie **Netflix**, **Disney+**, **Amazon Prime** und **Joyn**.
- Die vier Streaming-Layouts orientieren sich am Seitenaufbau der jeweiligen Dienste. Ihre Logos übernehmen sie nicht.
  - **Netflix:** Schwarz/Rot, Leiste oben, Banner über die ganze Breite, Reihen aus Querformat-Kacheln.
  - **Disney+:** dunkelblauer Verlauf, gerahmtes Banner, große Kacheln für Sender & Studios, weißer Rahmen beim Darüberfahren.
  - **Amazon Prime:** Nachtblau mit hellblauen Akzenten, Reiter als Knöpfe in der Leiste, abgerundetes Banner.
  - **Joyn:** Schwarz/Weiß mit Glas-Effekt. Die Farben kommen aus dem aktuellen Bannerbild und leuchten unscharf hinter der Seite.
- **Vorschau:** Die Einstellungsseite zeigt die echte Startseite verkleinert im gewählten Layout, umschaltbar zwischen Computer und Handy. „Layout übernehmen“ speichert. Technisch lädt ein iframe `/?tab=home&skin=<name>`, der Parameter wirkt nur eingebettet.
- **Speicherung:** Gespeichert wird in der Benutzer-Einstellung `layout`, über `PUT /api/me/prefs`. Damit gilt die Wahl im Browser, in der Desktop- und Android-App (beide zeigen die Web-Oberfläche) und am Samsung-TV.
- **TV-App ab 1.43.0:** Unter Info › „Layout & Design“ stellt man das Layout ein. Mit ↑ ↓ wechselt die ganze Ansicht sofort als Vorschau, OK übernimmt, Zurück verwirft.
- **Gemeinsame Bildschirme:** Anmeldung, Einrichtung, „Wer schaut?“ und Koppeln bleiben für alle im Laterna-Layout.
- **Dateien:** `app/web/static/skins.css` (Web) und der Abschnitt „layouts per profile“ in `app/tvapp/laterna/style.css` (TV, ohne CSS-Variablen für ältere Geräte).

### Ab 0.63: eigene Seitenstruktur pro Layout

Die Streaming-Layouts ändern nicht mehr nur Farben, sondern bringen in `app/web/static/skins.js` eine eigene Navigation, Startseite, Kacheln und Menüs mit.

- **Netflix:**
  - Leiste oben mit „Startseite · Serien · Filme · Neu & beliebt · Meine Liste · Durchsuchen ▾“, ausklappbarer Suche, Glocke und Profilmenü mit Profilen.
  - Ein großes Banner mit Titel-Logo, „Abspielen“ und „Weitere Infos“, rechts das Badge der Altersfreigabe.
  - Reihen mit Blätter-Pfeilen und Seitenanzeige, eine Top-10-Reihe mit Umriss-Ziffern.
  - Beim Darüberfahren klappt die Kachel zur Karte auf: ▶, +, ⌄, Bewertung in Grün, Freigabe, Laufzeit und Genres.
  - Am Handy: Poster-Banner und Filter-Chips.
- **Disney+:**
  - Icon-Leiste links, die mit Beschriftung aufklappt.
  - Banner-Karussell mit angeschnittenen Nachbarn und fünf Marken-Kacheln (Studios).
  - 16:9-Kacheln mit weißem Rahmen.
- **Prime Video:**
  - Text-Reiter oben, „Mediatheken ▾“, „Kategorien“ (Genres) und Profilmenü mit zwei Spalten.
  - Banner-Rotator mit „✓ Bei … inklusive“.
  - Karten öffnen sich beim Darüberfahren mit Play-Knopf und Kurzbeschreibung, dazu eine Top-10-Reihe.
- **Joyn:**
  - Pillen-Reiter „Home · Mediatheken ▾ · Kategorien ▾ · Neu & beliebt · Merkliste“.
  - Großes Spotlight-Banner, Reihe „Mediatheken“ mit den Sendern auf Glas-Kacheln.
  - Kacheln mit Titel darunter, Leuchten aus den Farben des Bannerbilds.
- **Titel-Logos:** Laterna lädt sie von TMDB in `extra.title_logo`, bevorzugt auf Deutsch, sonst auf Englisch. Sie stehen im Banner und auf der Detailseite. Neue Titel bekommen ihr Logo beim ersten Anzeigen im Hintergrund. Neuer Endpunkt: `/api/genres`.
- **TV-App 1.44.0:**
  - Prime und Joyn haben die Leiste oben, Netflix und Disney+ links.
  - Titel-Logos im Banner, Top-10-Reihe, Disney mit Marken-Kacheln und Joyn mit Mediatheken.

## Konto, Laterna Home und Server-Einstellungen (ab 0.6)

- **Kopfleiste:** Sie bietet die Reiter Startseite, Angesagt, Aktivität und Mein Profil sowie einen Regler für die Kartengröße. Rechts sitzen Dashboard und Einstellungen und ein Avatar-Menü mit Ankündigungen, Problemmeldungen, App-Installation, Hilfe, Tastaturkürzeln und Benutzerwechsel.
- **Konto:** Dazu gehören Profilbild, Name, E-Mail und Passwort, außerdem Zwei-Faktor-Anmeldung per Authenticator-App (TOTP). Weiter gibt es Home-PIN, Ton und Untertitel, die „Gesehen“-Anzeige, das Teilen von Aktivitäten, verbundene Konten und Konto löschen.
- **Laterna Home:** verwaltete Mitbenutzer mit optionaler 4-stelliger PIN, ein Gastkonto, „Wer schaut?“ unter `/switch` und Mediatheken-Zugriff pro Benutzer.
- **Haushalte:** Neben Laterna Home, dem Haushalt des Servers, bekommt jedes neue Konto ohne Admin-Rechte einen eigenen Haushalt und legt dort selbst Profile an, zum Beispiel für die Kinder. Nur die Mitglieder sehen sie, auch bei „Wer schaut?“ am Fernseher. Haushalts-Admins verwalten Mitglieder & Profile, Zugriff & Altersfreigaben, Geräte & Fernseher, Bildschirmschoner und Statistik ihres Haushalts. Unter Benutzer benennen die Admins Haushalte um und verschieben Konten und Profile mit „⇄ Haushalt“ in einen anderen oder einen neuen eigenen.
- **Laterna Web:** Allgemein, Qualität getrennt nach Heimnetz und Internet, Debug mit Direct Play und Direct Stream, Wiedergabegerät mit Untertitel-Stil, Einbrennen, Downmix-Normalisierung.
- **Server › Status:** Dashboard mit laufenden Wiedergaben und Statistik, Benachrichtigungen, Konvertierungen und gemeldete Probleme.
- **Server › Einstellungen:** Allgemein, Fernzugriff mit Erreichbarkeitsprüfung, Metadaten-Agenten, Mediathek, Netzwerk und Transcoder. Außerdem Sprachen, Geplante Aufgaben mit Sicherung, Optimierung und Aufräumen, Extras mit Trailer-Regeln und Vorspann, E-Mail, Google/Apple sowie Webhooks.
- **Server › Verwalten:** Mediatheken mit „Suchlauf abbrechen“, Optimierte Versionen, Benutzer, Fehlerbehebung mit DB-Optimierung und den Downloads für Protokoll und Datenbank, dazu eine Live-Konsole.
- **Detailseite:** Altersfreigabe, TMDB-Wertung, eigene Sterne und Rezensionen sowie Merkliste, Trailer von lokal oder YouTube, Gesehen, Bearbeiten, Teilen und „⋯“. Serien zeigen „Aktuell — S1 · F1“ und Staffeln mit Folgenzahl. Dazu kommen Besetzung & Crew, Rezensionen und „Anderswo anschauen“, die Daten liefern TMDB und JustWatch.
- **Nicht enthalten:** Live TV & DVR, Plugins und DLNA. DLNA bräuchte Host-Netzwerk für SSDP-Multicast. Ebenfalls fehlt die plex.tv-Synchronisierung.

## Netzwerkfreigaben (SMB / NFS)

Unter *Einstellungen › Bibliotheken* klickst du auf *Durchsuchen*: der Ordner-Dialog zeigt bereits eingebundene Freigaben,
die lokalen Ordner des Containers und *Netzwerk*. Dort sucht Laterna per Port-Scan nach SMB-/NFS-Servern (im Netz des
Browsers, der bekannten Freigaben und optional `LATERNA_SCAN_SUBNETS`), listet deren Freigaben (`smbclient -L`,
`showmount -e`), fragt bei Bedarf nach Benutzer/Passwort und lässt dich bis zum Film- oder Serienordner klicken. Beim
Auswählen wird die Freigabe dauerhaft unter `/mnt/shares/<name>` eingebunden und der Pfad in die Bibliothek übernommen.
Zum Blättern wird die Freigabe vorher nur temporär und schreibgeschützt unter `/mnt/shares/.probe/…` eingehängt (max. 15 min).

Dasselbe geht unter *Netzwerkfreigaben › Netzwerk durchsuchen…*; dort lässt sich eine Freigabe auch weiterhin manuell
eintragen (Host, Freigabe, Zugangsdaten). Bibliotheken auf einer getrennten Freigabe werden nicht gescannt (nichts wird
fälschlich als fehlend markiert).

Voraussetzung: der Container braucht Mount-Rechte. In Compose:

```yaml
    cap_add:
      - SYS_ADMIN
      - DAC_READ_SEARCH   # für SMB/CIFS
    security_opt:
      - apparmor=unconfined
```

Die App selbst läuft weiter unprivilegiert als `PUID`; nur `mount`/`umount` laufen per sudo-Regel als root.
SMB-Passwörter liegen in der Laterna-Datenbank und in einer 0600-Credentials-Datei unter `/config/shares/`, nie auf der
Kommandozeile. Für NFS muss die Freigabe auf dem NAS für die IP des Docker-Hosts freigegeben sein (NFSv3 reicht).
Standard-Optionen: SMB `vers=3.0,iocharset=utf8`, NFS `nfsvers=3,nolock,soft`; eigene Optionen lassen sich im Formular
ergänzen (z. B. `vers=2.1` für ältere NAS, `nfsvers=4`).

## E-Mail-Versand

*Einstellungen › E-Mail* kennt zwei Versandarten:

- **Eingebauter Mailserver (Direktversand):** Laterna fragt die MX-Einträge der Empfängerdomain ab und liefert auf Port 25
  selbst aus (STARTTLS, wenn der Empfänger es anbietet). Es wird nichts empfangen und kein Port geöffnet. Damit große
  Anbieter die Mails annehmen, braucht die Absenderdomain einen SPF-Eintrag und sollte DKIM nutzen: *DKIM-Schlüssel
  erzeugen* legt den Schlüssel unter `/config/mail/dkim.key` an, *Prüfen* zeigt die DNS-Einträge zum Kopieren und ob
  ausgehender Port 25 offen ist (bei Privatanschlüssen oft gesperrt).
- **Externer SMTP-Server:** klassisch über ein Mailkonto (Host, Port, STARTTLS/SSL, Benutzer, Passwort).

## Installation

Voraussetzung: ein Rechner mit Docker (Linux-Server, NAS mit Docker/Container Station, Raspberry Pi 4/5).

1. Ordner anlegen und die Vorlage holen:
   ```bash
   mkdir laterna && cd laterna
   curl -fsSLo docker-compose.yml https://raw.githubusercontent.com/Snaker-L/laterna/main/docker/compose.standalone.yaml
   ```
2. In `docker-compose.yml` die Pfade zu deinen Filmen und Serien eintragen (Abschnitt `volumes`), bei Bedarf
   `PUID`/`PGID` und `TZ` anpassen.
3. Starten: `docker compose up -d`
4. `http://<rechner>:8096` öffnen. Der Einrichtungsassistent legt das Admin-Konto an und fragt Servername,
   Fernzugriff, TMDB-Key und Mediatheken ab.
5. Unter **Einstellungen › Übersicht › Dashboard** zeigt die Checkliste „Einrichtung“, was noch fehlt
   (Mailversand, HTTPS, Sicherung …), jeweils mit Link zur passenden Seite.

**Zugangsdaten trägt jeder selbst ein:** Laterna enthält keine Schlüssel. TMDB-Key, Sonarr/Radarr/Lidarr,
Mailversand und Google/Apple-Anmeldung werden in den Einstellungen hinterlegt und liegen nur in der Datenbank
im Ordner `config/`.

Statt des fertigen Images lässt sich Laterna auch selbst bauen: Repository klonen, dann
`docker compose -f docker/compose.standalone.yaml up -d --build` (in der Datei `build:` statt `image:` verwenden).

## Updates

```bash
docker compose pull && docker compose up -d
```

In Portainer: Stack › „Pull and redeploy“. Automatisch geht es z. B. mit Watchtower.

- **Nichts muss neu installiert werden:** Datenbank, Einstellungen, Benutzer, Fortschritt und Poster liegen im Ordner
  `config/` außerhalb des Containers. Der neue Container übernimmt sie.
- Die Datenbank wird beim Start automatisch auf den neuen Stand gebracht. Vor größeren Umbauten legt Laterna eine
  Sicherung `laterna.db.bak-<Zeitstempel>` an, zusätzlich laufen die regelmäßigen Sicherungen (Geplante Aufgaben).
- Unter **Einstellungen › System › Allgemein** zeigt Laterna, ob eine neue Version erschienen ist.
- Die Samsung-TV-App und die Android-App kommen mit dem Image. Die Desktop-Installer lädt der Server vom GitHub-Release
  seiner Version nach. Die installierten Apps melden das Update danach selbst.
- Eine bestimmte Version statt der neuesten: `image: ghcr.io/snaker-l/laterna:0.71.0`.

## Einsatz im Portainer-Stack

Der Service-Block in `docker/compose.service.yaml` passt zu einem Stack mit den Variablen
`PUID`, `PGID`, `TZ`, `UMASK`, `CONFIG_PATH`, `DATA_PATH`, `CONTAINER_PREFIX`, `RESTART_POLICY`.

## Umgebungsvariablen

| Variable | Standard | Bedeutung |
|---|---|---|
| `PUID` / `PGID` / `UMASK` | 1000 / 1000 / 022 | Benutzer, unter dem Laterna läuft |
| `TZ` | UTC | Zeitzone |
| `LATERNA_PORT` | 8096 | HTTP-Port |
| `LATERNA_LIBRARIES` | – | Initiale Bibliotheken: `Name:movie\|tv:/pfad;…` |
| `LATERNA_TMDB_API_KEY` | – | TMDB-Key (alternativ in der UI setzen) |
| `LATERNA_METADATA_LANGUAGE` | de-DE | TMDB-Sprache |
| `LATERNA_HWACCEL` | auto | `auto`, `vaapi`, `nvenc`, `qsv`, `v4l2m2m`, `software`, Startwert (danach Einstellungen › Transcoder) |
| `LATERNA_VAAPI_DEVICE` | /dev/dri/renderD128 | Render-Node für VAAPI/QSV |
| `LATERNA_MAX_TRANSCODE_SESSIONS` | 4 | Parallele Transcodes |
| `LATERNA_TRANSCODE_THREADS` | 0 | ffmpeg-Threads (0 = automatisch) |
| `LATERNA_SCAN_INTERVAL_HOURS` | 6 | Automatischer Scan, 0 = aus |
| `LATERNA_SCAN_ON_STARTUP` | true | Scan beim Start |
| `LATERNA_SCAN_SUBNETS` | – | Zusätzliche Netze für die Server-Suche im Ordner-Dialog, z. B. `192.168.1.0/24,10.0.0.0/24` |
| `LATERNA_SESSION_DAYS` | 30 | Login-Gültigkeit, Startwert (danach Einstellungen › Fernzugriff) |
| `LATERNA_SECURE_COOKIES` | false | Anmelde-Cookies nur über HTTPS, Startwert (danach Einstellungen › Fernzugriff) |
| `LATERNA_UPDATE_REPO` | Snaker-L/laterna | GitHub-Repository, dessen Releases als Updates angezeigt werden (eigener Fork); leer = keine Update-Prüfung |
| `LATERNA_UPDATE_TOKEN` | – | Nur bei einem privaten Repository: GitHub-Token mit Leserecht (fine-grained, „Contents: Read-only“), damit die Update-Prüfung die Releases sieht und der Server die Desktop-Installer laden kann. Für `docker compose pull` zusätzlich einmal `docker login ghcr.io` mit einem Token mit „read:packages“ |
| `LATERNA_FFMPEG_PATH` / `LATERNA_FFPROBE_PATH` | ffmpeg / ffprobe | Eigenes ffmpeg (z. B. jellyfin-ffmpeg) einbinden |
| `LATERNA_LOG_LEVEL` | info | debug / info / warning |
| `LATERNA_MOUNT_ROOT` | /mnt/shares | Verzeichnis, unter dem Netzwerkfreigaben eingebunden werden |

## Hardware-Transcoding

| Hardware | Compose-Eintrag | Hinweis |
|---|---|---|
| Intel (Quick Sync) / AMD | `devices: [/dev/dri:/dev/dri]` | Treiber sind im Image (iHD, i965, mesa). Der Entrypoint fügt den Benutzer automatisch der Gerätegruppe hinzu. |
| NVIDIA | `runtime: nvidia` | nvidia-container-toolkit auf dem Host installieren. |
| Raspberry Pi | `devices: [/dev/video10, /dev/video11]` | 64-bit OS, `h264_v4l2m2m`. |
| Keine GPU | nichts | Software x264 `veryfast`. Auf schwachen CPUs 720p/480p wählen. |

Die Erkennung läuft beim Start und ist unter *Einstellungen → Transcoding & Hardware* sichtbar.
Schlägt ein Hardware-Transcode fehl, wird automatisch mit Software erneut gestartet.

## Ordnerstruktur der Medien

```
movies/
  Der Film (2019)/Der.Film.2019.1080p.mkv      poster.jpg, fanart.jpg, *.nfo optional
  Anderer Film (2021).mp4
tv/
  Die Serie (2020)/Season 01/Die Serie - S01E01 - Pilot.mkv
  Die Serie (2020)/Staffel 2/Die Serie 2x01.mp4
```

Untertitel neben der Datei: `Film.de.srt`, `Film.en.srt`.

## API-Beispiele

```bash
curl -H "X-Api-Key: <key>" http://host:8096/api/home
curl -H "X-Api-Key: <key>" http://host:8096/api/sessions        # aktive Wiedergaben (Admin)
curl -H "X-Api-Key: <key>" -X POST http://host:8096/api/scan    # Scan starten (Admin)
```

## Seerr / Jellyseerr (ab 0.51)

Laterna beantwortet die Teile der Jellyfin-API, die Seerr braucht (`app/api/jellyfin.py`): Server-Info,
Login über `/Users/AuthenticateByName`, Benutzer, Mediatheken, Titel mit TMDB-/IMDb-IDs, Staffeln/Episoden
und API-Schlüssel (`/Auth/Keys`). In Seerr als Servertyp **Jellyfin** wählen, Adresse und Port von Laterna
(8096) eintragen und mit einem **Laterna-Admin** anmelden. Konten mit Zwei-Faktor-Anmeldung können sich über
diese Schnittstelle nicht anmelden. Damit Seerr vorhandene Titel erkennt, braucht Laterna einen TMDB-Schlüssel.

## Entwicklung

```bash
python -m venv venv && venv/bin/pip install -r requirements.txt
LATERNA_CONFIG_DIR=./cfg LATERNA_TRANSCODE_DIR=./tmp LATERNA_LIBRARIES="Filme:movie:/pfad" \
  venv/bin/uvicorn app.main:app --reload --port 8096
```

Code: `app/scanner.py` (Scan/Parser), `app/metadata.py` (TMDB), `app/ffmpeg.py` (Erkennung, Kommandos),
`app/streaming.py` (Direct Play, Transcode-Sessions), `app/api/routes.py` (REST), `app/web/` (UI).

## Lizenz

Laterna steht unter der **GNU Affero General Public License v3.0 oder später** (`AGPL-3.0-or-later`), siehe [LICENSE](LICENSE).
Kurz: Laterna darf frei genutzt, verändert und weitergegeben werden. Wer eine veränderte Fassung anderen anbietet,
auch als Online-Dienst über das Netzwerk, muss deren Quellcode unter derselben Lizenz bereitstellen.

## Drittanbieter

- **TMDB:** This product uses the TMDB API but is not endorsed or certified by TMDB. Metadaten und Bilder stammen von
  [The Movie Database](https://www.themoviedb.org). Jede Installation braucht einen eigenen (kostenlosen) API-Key.
- **ffmpeg** wird im Docker-Image als eigenständiges Programm aus den Debian-Paketen mitgeliefert (GPL-Build mit x264/x265)
  und von Laterna nur aufgerufen. Quellcode und Lizenz: [ffmpeg.org](https://ffmpeg.org) bzw. die Debian-Quellpakete.
- **Samsung-TV-Installation:** SDB-Protokoll und Widget-Signierung sind eine Python-Portierung von
  [TizenSdb.Core](https://github.com/PatrickSt1991/tizen-sdb), die öffentlichen Samsung-Entwickler-CA-Zertifikate stammen aus
  [Apps2Samsung](https://github.com/Apps2Samsung/Apps2Samsung), beide MIT-Lizenz (siehe `app/tizen_ca/NOTICE.txt`).
- Python-Bibliotheken (FastAPI, uvicorn, httpx, Jinja2, lxml, cryptography u. a.) stehen unter MIT-, BSD-, Apache-2.0-
  bzw. ISC-Lizenzen; Desktop-App mit Electron (MIT).

