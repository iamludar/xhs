#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv nodejs npm android-tools-adb unzip

python3 -m pip install -r "$PROJECT_ROOT/requirements.txt"
npm install -g appium@2.19.0
appium driver install uiautomator2@4.2.3 || true

chmod +x "$PROJECT_ROOT/start_appium.sh" "$PROJECT_ROOT/run_once.sh"

echo "Setup complete."
echo "Reconnect the Android phone, accept USB debugging, then run:"
echo "  adb devices"
echo "  python3 env_check.py"
