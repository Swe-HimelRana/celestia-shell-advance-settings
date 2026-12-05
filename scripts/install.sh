#!/usr/bin/env bash
# Install Himel Settings for the current user.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
APP_ID="dev.himel.settings"
SHARE="$PREFIX/share"
BIN="$PREFIX/bin"
APP_HOME="$SHARE/himel-settings"

echo "==> Installing Himel Settings to $PREFIX"

mkdir -p "$BIN" "$APP_HOME" "$SHARE/applications" "$SHARE/licenses/himel-settings"

# App payload
rsync -a --delete \
  --exclude '__pycache__' \
  --exclude '*.pyc' \
  --exclude '.git' \
  "$ROOT/himel_settings" "$APP_HOME/"
install -m 755 "$ROOT/himel-settings" "$APP_HOME/himel-settings"
install -m 644 "$ROOT/README.md" "$APP_HOME/README.md"
install -m 644 "$ROOT/LICENSE" "$SHARE/licenses/himel-settings/LICENSE"

# Launcher on PATH
cat > "$BIN/himel-settings" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${APP_HOME}\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m himel_settings "\$@"
EOF
chmod 755 "$BIN/himel-settings"

# Desktop entry
cat > "$SHARE/applications/${APP_ID}.desktop" <<EOF
[Desktop Entry]
Name=Himel Settings
Comment=Tune Caelestia and Hyprland
Exec=${BIN}/himel-settings
Icon=preferences-desktop
Terminal=false
Type=Application
Categories=Settings;DesktopSettings;
StartupNotify=true
Keywords=caelestia;hyprland;gaps;wallpaper;startup;cron;
EOF

# Refresh desktop database if available
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$SHARE/applications" >/dev/null 2>&1 || true
fi

echo "==> Done."
echo "Run: himel-settings"
echo "Ensure $BIN is on your PATH (e.g. export PATH=\"\$HOME/.local/bin:\$PATH\")."
