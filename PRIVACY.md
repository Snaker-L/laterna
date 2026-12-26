# Datenschutzerklärung / Privacy Policy

**Stand: 26.12.2026** · [English version below](#english)

## Deutsch

### Wer verarbeitet die Daten?

Laterna ist ein selbst gehosteter Medienserver. Er läuft auf dem eigenen Server bzw. Computer der Person, die ihn installiert hat (im Folgenden „Betreiber“). Es gibt keinen zentralen Laterna-Dienst: Alle Daten bleiben auf dem Server des Betreibers. **Der Entwickler von Laterna erhält keine Daten** – weder Nutzungsdaten noch Inhalte noch Anmeldedaten.

### Wofür Laterna auf Google Drive, OneDrive und Dropbox zugreift

Der Betreiber kann einen Cloud-Speicher als Ziel für **Sicherungen** wählen. Nur dafür meldet er sich in Laterna bei Google Drive, Microsoft OneDrive oder Dropbox an. Laterna nutzt den Zugriff ausschließlich, um

- Sicherungsdateien hochzuladen,
- die vorhandenen Sicherungsdateien aufzulisten,
- eine Sicherung zum Wiederherstellen herunterzuladen und
- alte Sicherungen zu löschen (nach der eingestellten Anzahl („die letzten … Sicherungen behalten“) oder auf Wunsch des Betreibers).

Außerdem liest Laterna einmalig bei der Anmeldung den Namen bzw. die E-Mail-Adresse des Kontos, um anzuzeigen, mit welchem Konto die Verbindung besteht.

Die Daten gehen **direkt** zwischen dem Server des Betreibers und dem jeweiligen Anbieter hin und her. Es gibt keinen Zwischenserver.

### Welche Daten in der Sicherung liegen

Eine Sicherung ist eine Datei mit der Einrichtung des Laterna-Servers. Was sie enthält, wählt der Betreiber selbst aus:

- Einstellungen & Benutzer (Server-Einstellungen, Benutzer, Profile, Geräte, Mediatheken)
- Mediathek & Gesehen-Status (Titel, Metadaten, Fortschritt, Merkliste, Bewertungen, Verlauf)
- Bilder (Poster, Hintergründe)
- Profilbilder
- Zugangsdaten & Schlüssel (z. B. Passwörter von Netzwerkfreigaben)

Die Mediendateien selbst (Filme, Serien, Musik) sind **nicht** enthalten. Legt der Betreiber ein Sicherungspasswort fest, wird die Datei vor dem Hochladen verschlüsselt (AES-256-GCM). Ohne das Passwort lässt sie sich nicht öffnen.

### Laterna sieht nur die eigenen Dateien

- **Google Drive:** Laterna nutzt nur die Berechtigung `drive.file`. Damit sieht Laterna ausschließlich die Dateien und Ordner, die es selbst angelegt hat (Ordner „Laterna“). Auf alle anderen Dateien im Google Drive hat Laterna keinen Zugriff.
- **OneDrive:** Laterna nutzt die Berechtigung `Files.ReadWrite.AppFolder` und damit nur den eigenen App-Ordner („Apps › Laterna“). Anmeldungen, die mit einer Version vor 1.4.26 eingerichtet wurden, nutzen weiterhin den Ordner „Laterna“ ganz oben im OneDrive.
- **Dropbox:** Laterna nutzt eine App mit Zugriff nur auf den eigenen App-Ordner („Apps › Laterna-Backup“).

### Wo das Anmelde-Token gespeichert wird

Das Passwort des Google-, Microsoft- oder Dropbox-Kontos sieht Laterna nie. Nach der Anmeldung erhält Laterna vom Anbieter ein Token. Dieses Token wird **nur auf dem Server des Betreibers** gespeichert, in der Laterna-Datenbank im Konfigurationsordner. Die Weboberfläche zeigt es nicht an.

Sichert der Betreiber den Teil „Einstellungen & Benutzer“, steckt das Token auch in der Sicherungsdatei (verschlüsselt, wenn ein Sicherungspasswort gesetzt ist).

### Verbindung trennen und Daten löschen

- **Verbindung in Laterna trennen:** Unter Einstellungen › System › Sicherung ein anderes Ziel wählen und speichern. Laterna löscht damit das gespeicherte Token.
- **Zugriff beim Anbieter widerrufen:** Damit wird das Token sofort ungültig, auch wenn Laterna es noch hätte.
  - Google: https://myaccount.google.com/connections
  - Microsoft: https://account.live.com/consent/Manage
  - Dropbox: https://www.dropbox.com/account/connected_apps
- **Sicherungen löschen:** In Laterna unter Einstellungen › System › Sicherung einzelne Sicherungen löschen, oder den Ordner „Laterna“, „Apps › Laterna“ bzw. „Apps › Laterna-Backup“ direkt im Cloud-Speicher löschen.
- **Alles löschen:** Laterna deinstallieren und den Konfigurationsordner löschen. Damit sind alle Daten auf dem Server entfernt.

### Keine Weitergabe, keine Werbung, kein Tracking

Daten aus Google Drive, OneDrive und Dropbox werden nur für die oben beschriebenen Sicherungen verwendet. Laterna gibt sie nicht an Dritte weiter, nutzt sie nicht für Werbung und nicht zum Trainieren von KI-Modellen. Laterna enthält keine Werbung, keine Analyse- oder Tracking-Dienste und sendet keine Nutzungsstatistiken.

Die Nutzung von Daten, die Laterna über Google-APIs erhält, entspricht der [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), einschließlich der Anforderungen zur eingeschränkten Nutzung („Limited Use“).

Laterna fragt bei GitHub nach, ob es eine neue Version gibt. Dabei werden keine persönlichen Daten übertragen. Wie bei jeder Verbindung ins Internet sieht GitHub die IP-Adresse des Servers.

### Kontakt

laterna@gmx.at

---

<a id="english"></a>

## English

**Last updated: 2026-12-26**

### Who processes the data?

Laterna is a self-hosted media server. It runs on the own server or computer of the person who installed it (the "operator"). There is no central Laterna service: all data stays on the operator's server. **The developer of Laterna receives no data**: no usage data, no content and no login data.

### What Laterna uses Google Drive, OneDrive and Dropbox for

The operator can choose a cloud storage as the destination for **backups**. This is the only reason to sign in to Google Drive, Microsoft OneDrive or Dropbox in Laterna. Laterna uses this access only to

- upload backup files,
- list the existing backup files,
- download a backup in order to restore it, and
- delete old backups (beyond the configured number of backups to keep, or when the operator asks for it).

When the operator signs in, Laterna also reads the account's name or email address once, to show which account is connected.

Data travels **directly** between the operator's server and the provider. There is no server in between.

### What a backup contains

A backup is a file containing the setup of the Laterna server. The operator chooses what it includes:

- settings & users (server settings, users, profiles, devices, libraries)
- library & watch status (titles, metadata, progress, watchlist, ratings, history)
- images (posters, backdrops)
- profile pictures
- credentials & keys (e.g. passwords of network shares)

The media files themselves (movies, shows, music) are **not** included. If the operator sets a backup password, the file is encrypted before upload (AES-256-GCM). It cannot be opened without the password.

### Laterna only sees its own files

- **Google Drive:** Laterna only uses the `drive.file` scope. Laterna can therefore only see the files and folders it created itself (folder "Laterna"). It has no access to any other file in Google Drive.
- **OneDrive:** Laterna uses the `Files.ReadWrite.AppFolder` permission and therefore only its own app folder ("Apps › Laterna"). Connections set up with a version before 1.4.26 keep using the "Laterna" folder at the top level of OneDrive.
- **Dropbox:** Laterna uses an app that can only access its own app folder ("Apps › Laterna-Backup").

### Where the sign-in token is stored

Laterna never sees the password of the Google, Microsoft or Dropbox account. After sign-in, the provider gives Laterna a token. This token is stored **only on the operator's server**, in the Laterna database in the configuration folder. The web interface does not show it.

If the operator backs up "settings & users", the token is also part of the backup file (encrypted if a backup password is set).

### Disconnecting and deleting data

- **Disconnect in Laterna:** Under Settings › System › Backup, choose a different destination and save. Laterna then deletes the stored token.
- **Revoke access at the provider:** This invalidates the token immediately, even if Laterna still had it.
  - Google: https://myaccount.google.com/connections
  - Microsoft: https://account.live.com/consent/Manage
  - Dropbox: https://www.dropbox.com/account/connected_apps
- **Delete backups:** Delete individual backups in Laterna under Settings › System › Backup, or delete the "Laterna", "Apps › Laterna" or "Apps › Laterna-Backup" folder directly in the cloud storage.
- **Delete everything:** Uninstall Laterna and delete its configuration folder. This removes all data from the server.

### No sharing, no advertising, no tracking

Data from Google Drive, OneDrive and Dropbox is used only for the backups described above. Laterna does not share it with third parties, does not use it for advertising and does not use it to train AI models. Laterna contains no advertising, no analytics or tracking services, and sends no usage statistics.

Laterna's use of information received from Google APIs adheres to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

Laterna checks GitHub for new versions. No personal data is sent. As with any internet connection, GitHub sees the server's IP address.

### Contact

laterna@gmx.at
