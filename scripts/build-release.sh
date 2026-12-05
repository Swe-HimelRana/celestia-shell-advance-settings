#!/usr/bin/env bash
# Build release archives for Himel Settings.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="$(python3 -c 'from himel_settings import __version__; print(__version__)')"
NAME="himel-settings"
STAGE="dist/${NAME}-${VERSION}"
ARCHIVE_TAR="dist/${NAME}-${VERSION}.tar.gz"
ARCHIVE_ZIP="dist/${NAME}-${VERSION}.zip"

rm -rf dist
mkdir -p "$STAGE"

rsync -a \
  --exclude '__pycache__' \
  --exclude '*.pyc' \
  --exclude '.git' \
  --exclude 'dist' \
  --exclude '.gitignore' \
  ./ "$STAGE/"

# Ensure scripts are executable in the package
chmod +x "$STAGE/himel-settings" "$STAGE/scripts/"*.sh

tar -C dist -czf "$ARCHIVE_TAR" "${NAME}-${VERSION}"

if command -v zip >/dev/null 2>&1; then
  (cd dist && zip -qr "${NAME}-${VERSION}.zip" "${NAME}-${VERSION}")
else
  python3 - <<PY
import pathlib, zipfile
root = pathlib.Path("dist/${NAME}-${VERSION}")
out = pathlib.Path("$ARCHIVE_ZIP")
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
    for path in root.rglob("*"):
        if path.is_file():
            zf.write(path, path.relative_to(root.parent))
print(f"wrote {out}")
PY
fi

# Checksums
(
  cd dist
  sha256sum "${NAME}-${VERSION}.tar.gz" "${NAME}-${VERSION}.zip" > "${NAME}-${VERSION}.sha256"
)

echo "Built:"
ls -lh "$ARCHIVE_TAR" "$ARCHIVE_ZIP" "dist/${NAME}-${VERSION}.sha256"
echo "VERSION=${VERSION}"
