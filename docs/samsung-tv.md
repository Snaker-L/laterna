# Laterna auf dem Samsung-Fernseher – Anleitung

Diese Anleitung beschreibt, wie du die Laterna-App auf einen Samsung-Fernseher bringst. Das Einspielen
geschieht über die Weboberfläche von Laterna. Am Fernseher und am Computer sind ein paar einmalige
Handgriffe nötig. Du brauchst Administratorrechte in Laterna.

Derzeit gibt es eine **Test-App**. Mit ihr prüfst du, ob Verbindung, Zertifikat und Installation bei deinem
Fernseher klappen. Die vollständige Laterna-TV-App wird später auf demselben Weg installiert.

## Was du brauchst

- Einen Samsung-Smart-TV mit Tizen, also Modelle ab etwa 2015.
- Fernseher und Laterna-Server im selben Heimnetz.
- Ein kostenloses **Samsung-Konto**. Es ist dasselbe Konto wie für Smart Hub, ein neues legst du unter account.samsung.com an.
- Einen Computer mit Browser. Unter Windows brauchst du PowerShell, unter macOS oder Linux Python 3. Beides ist meist vorinstalliert.

## Schritt 1: Entwicklermodus am Fernseher einschalten

1. Fernseher einschalten und die **Apps**-Übersicht öffnen. Sie liegt im Smart Hub unter „Apps“.
2. Auf der Fernbedienung nacheinander **1 2 3 4 5** drücken. Hat deine Fernbedienung keine Zifferntasten,
   nimm die Bildschirm-Zifferntaste „123“. Es erscheint das Fenster „Developer Mode“.
3. **Developer mode** auf **On** stellen.
4. Bei **Host PC IP** die Adresse des Laterna-Servers eintragen. Laterna zeigt sie unter
   *Einstellungen › Samsung TV* groß an, zum Beispiel `192.168.1.10`.
5. Mit **OK** bestätigen.
6. Den Fernseher **komplett neu starten**. Dafür die Ein/Aus-Taste lange drücken, bis das Samsung-Logo erscheint,
   oder kurz den Stecker ziehen. Ein normales Aus- und Einschalten reicht nicht.
7. Nach dem Neustart steht in der Apps-Übersicht oben „Developer Mode“.

## Schritt 2: Fernseher mit Laterna verbinden

1. In Laterna *Einstellungen › Samsung TV* öffnen.
2. **Fernseher im Netzwerk suchen** klicken. Laterna findet eingeschaltete Samsung-Fernseher von selbst.
3. Beim gewünschten Gerät auf **Verbinden** klicken. Wird nichts gefunden, die IP-Adresse des Fernsehers
   eintragen. Du findest sie am Fernseher unter *Einstellungen › Allgemein › Netzwerk › Netzwerkstatus*.
4. Laterna liest die Geräte-ID und zeigt den Fernseher in der Tabelle.

Steht dort „nicht erreichbar“, ist der Entwicklermodus nicht aktiv. Prüfe dann Schritt 1 erneut, vor allem die IP und den Neustart.

## Schritt 3: Bei Samsung anmelden

Eigene Apps verlangen bei Samsung ein Entwicklerzertifikat. Es ist kostenlos und an deine Fernseher gebunden.
Laterna holt es mit deiner Samsung-Anmeldung.

1. Auf **Anmeldung starten** klicken. Laterna zeigt einen Befehl.
2. Diesen Befehl auf **deinem Computer** ausführen:
   - **Windows:** Startmenü öffnen, „PowerShell“ eintippen und öffnen. Den Befehl mit Rechtsklick einfügen, dann Enter.
   - **macOS/Linux:** Terminal öffnen, den Befehl einfügen, dann Enter.
3. Der Browser öffnet die Samsung-Anmeldung. Dort mit deinem Samsung-Konto anmelden.
4. Danach zeigt der Browser „Anmeldung an Laterna übergeben“. Das Fenster kannst du schließen.
5. In Laterna erscheint nach ein paar Sekunden „Zertifikat für … Fernseher erstellt“.

Zum Hintergrund: Samsung schickt das Anmeldeergebnis nur an `localhost` auf dem Computer, auf dem du dich
angemeldet hast. Der kleine Helfer nimmt es dort einmalig entgegen und reicht es an Laterna weiter. Danach beendet er sich.
Er installiert nichts und braucht keine Administratorrechte.

Verbindest du später einen weiteren Fernseher, musst du dich noch einmal anmelden. Das Zertifikat wird dann für alle Geräte neu ausgestellt.

## Schritt 4: App installieren

1. In der Tabelle beim Fernseher auf **Test-App installieren** klicken.
2. Laterna baut und signiert die App, lädt sie auf den Fernseher und installiert sie. Den Fortschritt siehst du live.
3. Die App startet danach von selbst und liegt unter *Apps* als **Laterna Test**.
4. Die Test-App zeigt, ob der Fernseher den Server erreicht. Außerdem zeigt sie jede gedrückte Taste der Fernbedienung an.
   Mit der **Zurück**-Taste beendest du sie.

## Wenn etwas nicht klappt

| Meldung | Ursache und Lösung |
|---|---|
| „nicht erreichbar“ | Entwicklermodus aus, falsche Host-PC-IP oder kein vollständiger Neustart. Schritt 1 wiederholen. Nach Firmware-Updates ist der Modus manchmal wieder aus. |
| „Geräte-ID nicht lesbar“ | Ältere Fernseher antworten beim ersten Versuch oft nicht. Fernseher kurz ausschalten und erneut verbinden. |
| „Samsung lehnt die Anmeldung ab“ | Das Anmelde-Token gilt nur kurz. Anmeldung neu starten und gleich durchführen. |
| „Installation fehlgeschlagen (118 …)“ | Eine App mit gleichem Namen und anderem Zertifikat ist installiert. Am Fernseher unter Apps löschen und erneut installieren. |
| „Zertifikat erst später gültig“ | Samsung stellt Zertifikate gelegentlich mit Startzeit in der Zukunft aus. Ein paar Minuten warten. |
| Der Helfer startet nicht | Bei Windows prüfen, ob der Befehl in PowerShell und nicht in der Eingabeaufforderung läuft. Alternativ in Laterna „Ohne Helfer“ aufklappen. |

## Entwicklermodus wieder ausschalten

Wieder in der Apps-Übersicht **1 2 3 4 5** eingeben, dann „Developer mode“ auf **Off** stellen und den Fernseher neu starten.
Installierte Apps bleiben erhalten. Für neue Versionen musst du den Modus aber wieder einschalten.
