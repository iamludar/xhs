#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

mkdir -p data/post_queue data/post_done data/post_failed data/logs

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi

. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m compileall publish_note.py publish_queue.py random_browse.py recon.py inbox.py dashboard.py monitor.py scheduler.py env_check.py xhs_monitor tests
python -m unittest discover -s tests -v

chmod +x deploy/*.sh run_once.sh start_appium.sh setup_ubuntu.sh || true

if command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
  sudo install -m 0644 deploy/systemd/*.service /etc/systemd/system/
  sudo install -m 0644 deploy/systemd/*.timer /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable --now xhs-appium@4723.service xhs-appium@4725.service
  sudo systemctl enable --now xhs-publish-queue.timer
  sudo systemctl enable --now xhs-monitor.timer
  sudo systemctl enable --now xhs-dashboard.service
  sudo systemctl enable --now xhs-inbox.timer
  sudo systemctl restart xhs-appium@4723.service xhs-appium@4725.service
else
  USER_SYSTEMD_DIR="${HOME}/.config/systemd/user"
  mkdir -p "$USER_SYSTEMD_DIR"
  for unit in deploy/systemd/*.service deploy/systemd/*.timer; do
    sed '/^User=/d;/^Group=/d;s/^WantedBy=multi-user.target$/WantedBy=default.target/' "$unit" > "$USER_SYSTEMD_DIR/$(basename "$unit")"
  done
  systemctl --user daemon-reload
  STARTED_APPIUM=()
  ensure_user_appium() {
    local port="$1"
    local unit="xhs-appium@$1.service"
    if systemctl --user is-active --quiet "$unit"; then
      # We own this port; keep it enabled and restart it below.
      systemctl --user enable "$unit"
      STARTED_APPIUM+=("$unit")
    elif ss -ltn | grep -q ":$port "; then
      echo "Port $port is already in use by another service; keeping user $unit stopped."
      systemctl --user disable --now "$unit" 2>/dev/null || true
    else
      systemctl --user enable --now "$unit"
      STARTED_APPIUM+=("$unit")
    fi
  }
  ensure_user_appium 4723
  ensure_user_appium 4725
  systemctl --user enable --now xhs-publish-queue.timer
  systemctl --user enable --now xhs-monitor.timer
  systemctl --user enable --now xhs-dashboard.service
  systemctl --user enable --now xhs-inbox.timer
  if ((${#STARTED_APPIUM[@]})); then
    systemctl --user restart "${STARTED_APPIUM[@]}"
  fi
fi

echo "Server update complete."
