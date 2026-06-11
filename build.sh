#!/usr/bin/env bash
# Build a PokerNight executable on Linux/macOS.
set -e
pip install pygame pyinstaller
pyinstaller PokerNight.spec --noconfirm
echo
echo "Build complete: dist/PokerNight"
