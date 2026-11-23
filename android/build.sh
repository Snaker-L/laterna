#!/bin/sh
# Builds the Laterna APK without Gradle. Mounts: /project (this dir + tvapp copy), /out (server <config>/desktop),
# /sign (signing key, must survive: Android only accepts updates signed with the same key), /sdk (SDK cache).
set -eu
SDK=/sdk; BT=34.0.0; PLAT=android-34
command -v unzip >/dev/null && command -v zip >/dev/null && command -v curl >/dev/null || { apt-get update -qq && apt-get install -y -qq unzip zip curl >/dev/null; }
if [ ! -x "$SDK/build-tools/$BT/aapt2" ] || [ ! -f "$SDK/platforms/$PLAT/android.jar" ]; then
  mkdir -p "$SDK/cmdline-tools"
  curl -fsSL https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip -o /tmp/clt.zip
  rm -rf "$SDK/cmdline-tools/latest" && unzip -q /tmp/clt.zip -d /tmp/clt && mv /tmp/clt/cmdline-tools "$SDK/cmdline-tools/latest"
  yes | "$SDK/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$SDK" --licenses >/dev/null
  "$SDK/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$SDK" "build-tools;$BT" "platforms;$PLAT" >/dev/null
fi
B="$SDK/build-tools/$BT"; JAR="$SDK/platforms/$PLAT/android.jar"
cd /project
NAME=$(sed -n 's/^versionName=//p' version.properties); CODE=$(sed -n 's/^versionCode=//p' version.properties)
W=/tmp/build; rm -rf $W; mkdir -p $W/gen/app/laterna/android $W/classes $W/dex $W/assets/tv

# TV interface (same as the Samsung app); the server address is filled in at runtime
for f in index.html app.js style.css logo.svg; do sed "s/@@VERSION@@/$NAME/g" "tvapp/$f" > "$W/assets/tv/$f"; done
# downloads page of the phone/tablet app ("Offline verfügbar"), works without the server
cp assets/downloads.html "$W/assets/tv/downloads.html"
cp assets/offline-api.js "$W/assets/tv/offline-api.js"   # offline: answers the data calls of the saved interface
cat > $W/gen/app/laterna/android/Version.java <<JAVA
package app.laterna.android;
final class Version { static final String NAME = "$NAME"; static final String DEFAULT_SERVER = "${DEFAULT_SERVER:-}"; }
JAVA

"$B/aapt2" compile --dir res -o $W/res.zip
"$B/aapt2" link -o $W/base.apk -I "$JAR" --manifest AndroidManifest.xml -A $W/assets --java $W/gen \
  --min-sdk-version 21 --target-sdk-version 34 --version-code "$CODE" --version-name "$NAME" $W/res.zip
javac -nowarn -source 8 -target 8 -encoding UTF-8 -classpath "$JAR" -d $W/classes $(find src $W/gen -name '*.java') 2>&1 | grep -v "^warning\|^Note\|bootstrap" || true
"$B/d8" --release --min-api 21 --lib "$JAR" --output $W/dex $(find $W/classes -name '*.class')
(cd $W/dex && zip -qj ../base.apk classes.dex)
"$B/zipalign" -p -f 4 $W/base.apk $W/aligned.apk

if [ ! -f /sign/laterna.jks ] && [ -n "${REQUIRE_KEY:-}" ]; then
  echo "Signierschlüssel fehlt in /sign (REQUIRE_KEY gesetzt), breche ab" >&2; exit 1
fi
if [ ! -f /sign/laterna.jks ]; then
  head -c 32 /dev/urandom | base64 | tr -d '/+=' > /sign/pass; chmod 600 /sign/pass
  keytool -genkeypair -keystore /sign/laterna.jks -storepass "$(cat /sign/pass)" -keypass "$(cat /sign/pass)" -alias laterna \
    -keyalg RSA -keysize 3072 -validity 12000 -dname "CN=Laterna" >/dev/null 2>&1
  chmod 600 /sign/laterna.jks
fi
OUT="Laterna-$NAME.apk"
"$B/apksigner" sign --ks /sign/laterna.jks --ks-pass file:/sign/pass --ks-key-alias laterna --out "$W/$OUT" $W/aligned.apk
"$B/apksigner" verify "$W/$OUT"
rm -f /out/Laterna-*.apk
cp "$W/$OUT" /out/
printf '{"version": "%s", "code": %s, "built": %s, "files": [{"platform": "android", "name": "%s"}]}\n' "$NAME" "$CODE" "$(date +%s)" "$OUT" > /out/android.json
ls -la /out/*.apk /out/android.json
