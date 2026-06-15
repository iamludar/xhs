# Deployment

This project is deployed by pushing to the server-side Git remote:

```bash
git push deploy main
```

The server keeps:

- bare Git repository: `/home/ludar/git/xhs.git`
- checked-out app: `/home/ludar/apps/xhs`
- scheduler service: `xhs-scheduler.service`

On every push to `main`, the server hook checks out the latest code, creates or updates `.venv`, installs `requirements.txt`, runs a Python compile check, and restarts the scheduler service.

Useful server commands:

```bash
systemctl --user status xhs-scheduler.service
journalctl --user -u xhs-scheduler.service -f
```
