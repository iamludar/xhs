# XHS Android Automation

Ubuntu-first automation for two Android phones connected to an Ubuntu server. The project supports:

- Xiaohongshu image-note publishing from UTF-8 JSON manifests.
- Local publish queue under `data/post_queue/`.
- Random browsing by persona.
- Account and logged-in self metrics monitoring with SQLite history.
- Dual Appium services for two phones.

The server is intended to run independently after code is pushed to GitHub.

## Deployment Model

Development machine:

```bash
git push origin main
```

GitHub Actions SSHes into the Ubuntu server and runs:

```bash
cd /home/ludar/apps/xhs
git fetch origin main
git reset --hard origin/main
bash deploy/server_update.sh
```

The old `git push deploy main` bare-repo workflow is no longer used.

## Server Setup

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv nodejs npm android-tools-adb git
sudo npm install -g appium@2.19.0
appium driver install uiautomator2@4.2.3

git clone https://github.com/iamludar/xhs.git /home/ludar/apps/xhs
cd /home/ludar/apps/xhs
cp config.example.yaml config.local.yaml
bash deploy/server_update.sh
```

Connect both phones and confirm:

```bash
adb devices -l
python env_check.py
```

## Local Server Files

These files/directories stay on the server and are not committed:

- `config.local.yaml`
- `config.phone1.env`, `config.phone2.env`
- `data/post_queue/`
- `data/post_done/`
- `data/post_failed/`
- `data/xhs_monitor.sqlite3`
- logs under `data/`

## Publish Queue

Create a directory per note:

```text
data/post_queue/20260626_phone1/
  manifest.json
  image.png
```

Example `manifest.json`:

```json
{
  "enabled": true,
  "publish_after": "2026-06-26T10:00:00+08:00",
  "device": "GEL5T19911014534",
  "appium_url": "http://127.0.0.1:4723",
  "system_port": 8200,
  "mjpeg_server_port": 9200,
  "images": ["/home/ludar/apps/xhs/data/post_queue/20260626_phone1/image.png"],
  "title": "标题",
  "body": "正文",
  "tags": ["在职读研", "MBA"]
}
```

Run manually:

```bash
. .venv/bin/activate
python publish_queue.py --limit 1
```

Or publish one manifest directly:

```bash
. .venv/bin/activate
python publish_note.py --manifest-json data/post_queue/20260626_phone1/manifest.json --dry-run
python publish_note.py --manifest-json data/post_queue/20260626_phone1/manifest.json --publish --confirm-token publish-xxxx
```

Publishing uses Android media `content://` URIs after pushing images to the phone gallery, which avoids blank image drafts.

## Random Browsing

Manual:

```bash
python random_browse.py --config config.local.yaml --persona "职场学习人群" --keywords "学历提升,在职读研,MBA" --max-minutes 30
```

Systemd profile files can override defaults:

```bash
cat > config.phone1.env <<'EOF'
XHS_CONFIG=/home/ludar/apps/xhs/config.local.yaml
XHS_PERSONA=职场学习人群
XHS_KEYWORDS=学历提升,在职读研,MBA
XHS_MAX_MINUTES=30
EOF
```

Run:

```bash
sudo systemctl start xhs-random-browse@phone1.service
```

## Recon

Read-only reconnaissance of note comments to find prospective customers and peers:

```bash
. .venv/bin/activate
python recon.py --config config.20a22a590707.yaml --keywords "国际硕士,免联考硕士" --max-minutes 20
```

Searches each keyword, opens up to 5 notes per keyword, records comments with
rule-based intent tags, then visits the profiles of high-intent commenters
(budget capped, 10 per run by default). Results land in
`data/xhs_monitor.sqlite3` (`recon_*` tables), profile screenshots under
`data/recon_profiles/`, and `data/latest_recon_leads.csv` for follow-up.

## Dashboard

Lead conversion kanban served on the LAN:

```bash
. .venv/bin/activate
python dashboard.py --data-dir data/mutual_20a22a590707 --host 0.0.0.0 --port 8080
```

Open `http://<server-ip>:8080`. The board shows recon leads grouped by funnel
stage (新线索 → 已加微信 → 已成交), competitor leads in a separate section,
per-lead event timelines, screenshot links, stage switching and manual
touchpoint logging. API: `GET /api/leads`, `GET /api/stats`,
`POST /api/leads/<id>/stage`, `POST /api/leads/<id>/events`.

## Inbox scraping

Read-only scraping of the enterprise account inbox (DM conversation list +
comment notifications) on the persona/enterprise phone:

```bash
python inbox.py --config config.A3QU9X3504W02849.yaml --data-dir data/mutual_20a22a590707
```

Scheduled every 30 minutes by `xhs-inbox.timer`. New DMs/comment notifications
from known leads are auto-attached to their kanban cards as events.

## Monitoring

One-off:

```bash
python monitor.py --config config.local.yaml --once --self
```

Scheduled monitoring is managed by:

```bash
sudo systemctl status xhs-monitor.timer
```

## Services

Installed by `deploy/server_update.sh`:

- `xhs-appium@4723.service`
- `xhs-appium@4725.service`
- `xhs-publish-queue.service`
- `xhs-publish-queue.timer`
- `xhs-random-browse@phone1.service`
- `xhs-random-browse@phone2.service`
- `xhs-monitor.service`
- `xhs-monitor.timer`

## Tests

```bash
python -m unittest discover -s tests -v
python -m compileall publish_note.py publish_queue.py random_browse.py recon.py inbox.py dashboard.py monitor.py scheduler.py env_check.py xhs_monitor tests
```
