#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")/.."

python3 -m venv .venv-build-macos
source .venv-build-macos/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v

export FFMPEG_BIN_DIR="$(dirname "$(command -v ffmpeg)")"
python -m PyInstaller --noconfirm --clean AutoResizeTool_macOS.spec

codesign --force --deep --sign - dist/AutoResizeTool.app
codesign --verify --deep --strict dist/AutoResizeTool.app
file dist/AutoResizeTool.app/Contents/MacOS/AutoResizeTool | grep -q "arm64"

rm -f dist/AutoResizeTool-macOS-Apple-Silicon.zip
ditto -c -k --sequesterRsrc --keepParent \
  dist/AutoResizeTool.app \
  dist/AutoResizeTool-macOS-Apple-Silicon.zip

echo "Built dist/AutoResizeTool-macOS-Apple-Silicon.zip"
