# Laterna für Android, Android TV, Google TV und Fire TV

Eine App für alle Android-Geräte (ab Android 5):

- **Handy & Tablet:** die normale Laterna-Oberfläche des Servers.
- **Fernseher und Sticks** (Android TV, Google TV, Fire TV): die Fernseh-Oberfläche der Samsung-App, bedient mit der Fernbedienung.
  Zurück, Play/Pause, Spulen und Kanal ± funktionieren. Die Menü-Taste öffnet „Server ändern“.

Die App wird mit der öffentlichen Adresse des Servers vorbelegt (Fernzugriff › Öffentliche Adresse) und funktioniert
damit zu Hause und unterwegs. Sie prüft beim Start und alle 6 Stunden, ob der Server eine neuere Version hat, und
installiert sie nach Bestätigung selbst.

## Installieren

- **Handy/Tablet:** Einstellungen › Handy & Tablet, QR-Code scannen oder `<server>/apk` öffnen.
- **Fire TV / Android TV:** Die App „Downloader“ installieren, Installation aus unbekannten Quellen für Downloader erlauben,
  dann `<server>/apk` eingeben. Details in Einstellungen › Android TV & Fire TV.
- Am Fernseher erscheint beim ersten Start ein Code, der unter `<server>/link` eingegeben wird.

**iPhone/iPad:** keine eigene App (bräuchte Mac und Apple-Entwicklerkonto). Laterna in Safari öffnen, Teilen ›
Zum Home-Bildschirm.

## Für Admins: neu bauen

Quellcode in `android/` (reines Android ohne Gradle/AndroidX). Gebaut wird in `eclipse-temurin:17-jdk` mit
`android/build.sh`. Die TV-Oberfläche kommt aus `app/tvapp/laterna/` (beim Bauen nach `/project/tvapp` kopiert).

Mounts: `/out` = `<config>/desktop` (APK + `android.json`), `/sign` = Signierschlüssel, `/sdk` = SDK-Cache.
Der Schlüssel in `/sign` (`laterna.jks`, `pass`) **muss erhalten bleiben**: Android installiert Updates nur mit demselben
Schlüssel. Für ein Update `versionName` und `versionCode` in `android/version.properties` erhöhen.
