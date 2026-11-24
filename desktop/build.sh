#!/bin/sh
# Builds all installers inside electronuserland/builder:wine; /out is the server's <config>/desktop directory.
set -eu
cd /project
npm install --no-audit --no-fund --loglevel=error
# TARGETS: in GitHub Actions nur --linux --mac; der Windows-Installer kommt vom Windows-Runner (WIN_DIR)
npx electron-builder ${TARGETS:---win --linux --mac} --publish never
VERSION=$(node -p "require('./package.json').version")

# macOS: Apple Silicon refuses to start unsigned code, so sign ad hoc (no Apple account involved)
command -v zip >/dev/null || { apt-get update -qq && apt-get install -y -qq zip >/dev/null; }
RC=0.29.0
curl -fsSL "https://github.com/indygreg/apple-platform-rs/releases/download/apple-codesign%2F$RC/apple-codesign-$RC-x86_64-unknown-linux-musl.tar.gz" | tar xz -C /tmp
RCODESIGN=$(find /tmp -name rcodesign -type f | head -1)
for d in dist/mac dist/mac-arm64; do
  arch=$([ "$d" = dist/mac ] && echo x64 || echo arm64)
  "$RCODESIGN" sign "$d/Laterna.app"
  (cd "$d" && zip -qry "/project/dist/Laterna-$VERSION-mac-$arch.zip" Laterna.app)
done

WIN="Laterna-Setup-$VERSION.exe"
[ -n "${WIN_DIR:-}" ] && cp "$WIN_DIR/$WIN" "dist/$WIN"
LIN=$(cd dist && ls Laterna-*.AppImage | head -1)
rm -f /out/Laterna-Setup-* /out/Laterna-*-mac-*.zip /out/Laterna-*.AppImage
cp "dist/$WIN" "dist/$LIN" "dist/Laterna-$VERSION-mac-arm64.zip" "dist/Laterna-$VERSION-mac-x64.zip" /out/
cat > /out/latest.json <<JSON
{"version": "$VERSION", "built": $(date +%s), "files": [
  {"platform": "windows-x64", "name": "$WIN"},
  {"platform": "mac-arm64", "name": "Laterna-$VERSION-mac-arm64.zip"},
  {"platform": "mac-x64", "name": "Laterna-$VERSION-mac-x64.zip"},
  {"platform": "linux-x64", "name": "$LIN"}]}
JSON
ls -la /out
