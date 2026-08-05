# Deployment

Production deployment is driven by GitHub `origin/main`.

```text
git push origin main
  -> GitHub Actions
  -> rsync code into /home/ludar/apps/xhs (the server itself cannot reach GitHub)
  -> SSH into Ubuntu
  -> ./deploy/server_update.sh
```

The rsync step excludes server-local state: `data/`, `.venv/`, `config.yaml`,
`config.local.yaml`, `config.*.env`, and per-device `config.*.yaml` files
(`config.example.yaml` is still updated).

Required GitHub repository secrets:

- `XHS_SERVER_HOST`
- `XHS_SERVER_USER`
- `XHS_SERVER_SSH_KEY`
- `XHS_SERVER_PORT`

First-time server setup:

```bash
mv /home/ludar/apps/xhs /home/ludar/apps/xhs.backup.$(date +%Y%m%d_%H%M%S) 2>/dev/null || true
git clone https://github.com/iamludar/xhs.git /home/ludar/apps/xhs
cd /home/ludar/apps/xhs
cp config.example.yaml config.local.yaml
bash deploy/server_update.sh
```

Manual server update:

```bash
cd /home/ludar/apps/xhs
git fetch origin main
git reset --hard origin/main
bash deploy/server_update.sh
```

Useful checks:

```bash
systemctl status xhs-appium@4723.service xhs-appium@4725.service
systemctl status xhs-publish-queue.timer xhs-monitor.timer
journalctl -u xhs-publish-queue.service -n 100
```
