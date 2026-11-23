Wird beim Release von GitHub Actions gefüllt (APK + android.json) und landet im Docker-Image unter /app/clients.
Der Server kopiert die APK beim Start nach <config>/desktop, wenn sie neuer ist (app/clients.py). Lokal bleibt der Ordner leer.
