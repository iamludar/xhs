# Deployment

This project is deployed by pushing to the server-side Git remote:

```bash
git push deploy main
```

The server keeps:

- bare Git repository: `/home/ludar/git/xhs.git`
- checked-out app: `/home/ludar/apps/xhs`
- Appium service: `xhs-appium.service`
- scheduler service: `xhs-scheduler.service`

On every push to `main`, the server hook checks out the latest code, creates or updates `.venv`, installs `requirements.txt`, runs a Python compile check, and restarts the Appium and scheduler services.

Useful server commands:

```bash
sudo systemctl status xhs-appium.service
sudo systemctl status xhs-scheduler.service
sudo journalctl -u xhs-scheduler.service -f
```
