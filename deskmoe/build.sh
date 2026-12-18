#!/bin/zsh
# Builds "Desk Moe.app" from main.swift + assets/ and puts it on the Desktop.
# Art changed in Moe Fights? Run ./build_assets.py first.
set -e
cd "$(dirname "$0")"
APP="build/Desk Moe.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O main.swift -o "$APP/Contents/MacOS/DeskMoe"
cp -R assets "$APP/Contents/Resources/assets"
cp icon.icns "$APP/Contents/Resources/icon.icns"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Desk Moe</string>
  <key>CFBundleDisplayName</key><string>Desk Moe</string>
  <key>CFBundleIdentifier</key><string>com.80eggs.deskmoe</string>
  <key>CFBundleExecutable</key><string>DeskMoe</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
codesign --force --sign - "$APP"
rm -rf ~/Desktop/"Desk Moe.app"
cp -R "$APP" ~/Desktop/
echo "built ~/Desktop/Desk Moe.app"
