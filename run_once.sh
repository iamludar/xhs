#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANDROID_HOME_DIR="${ANDROID_HOME:-$PROJECT_ROOT/.tools/android-sdk}"

export ANDROID_HOME="$ANDROID_HOME_DIR"
export ANDROID_SDK_ROOT="$ANDROID_HOME_DIR"
export PATH="$ANDROID_HOME_DIR/platform-tools:$PATH"

python3 "$PROJECT_ROOT/monitor.py" --once
