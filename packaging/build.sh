#!/bin/sh
# Build a standalone paiv into dist/paiv/.
# Run from anywhere; the script uses the Python that is on PATH.
set -eu
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python}"
"$PYTHON" -m pip install --upgrade --disable-pip-version-check pyinstaller
PYINSTALLER_CONFIG_DIR="${PYINSTALLER_CONFIG_DIR:-.pyinstaller}" \
    "$PYTHON" -m PyInstaller --noconfirm --clean packaging/paiv.spec

echo
echo "Built:"
echo "  dist/paiv/paiv   (setup, doctor, CLI)"
echo "  dist/paiv/paivw  (tray daemon)"
