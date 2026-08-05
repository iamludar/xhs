from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .publisher import confirmation_token, draft_from_manifest

LOGGER = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_publish_after(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def load_manifest(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def manifest_ready(raw: dict, now: datetime) -> bool:
    if not raw.get("enabled", True):
        return False
    publish_after = parse_publish_after(raw.get("publish_after"))
    return publish_after is None or publish_after <= now


def archive_manifest(manifest: Path, target_root: Path) -> Path:
    target_root.mkdir(parents=True, exist_ok=True)
    target = target_root / manifest.parent.name
    if target.exists():
        target = target_root / f"{manifest.parent.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    shutil.move(str(manifest.parent), str(target))
    return target


def publish_manifest(manifest: Path, python: str, app_root: Path) -> subprocess.CompletedProcess:
    raw = load_manifest(manifest)
    draft = draft_from_manifest(manifest)
    token = confirmation_token(draft)
    command = [
        python,
        "publish_note.py",
        "--manifest-json",
        str(manifest),
        "--publish",
        "--confirm-token",
        token,
    ]
    if raw.get("device"):
        command += ["--device", str(raw["device"])]
    if raw.get("appium_url"):
        command += ["--appium-url", str(raw["appium_url"])]
    if raw.get("system_port"):
        command += ["--system-port", str(raw["system_port"])]
    if raw.get("mjpeg_server_port"):
        command += ["--mjpeg-server-port", str(raw["mjpeg_server_port"])]
    if raw.get("init_device"):
        command += ["--init-device"]

    return subprocess.run(
        command,
        cwd=app_root,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=int(raw.get("timeout_seconds") or 300),
    )


def run_queue(queue_dir: Path, done_dir: Path, failed_dir: Path, app_root: Path, limit: int = 0) -> int:
    python = sys.executable
    processed = 0
    failures = 0
    for manifest in sorted(queue_dir.glob("*/manifest.json")):
        if limit and processed >= limit:
            break
        raw = load_manifest(manifest)
        if not manifest_ready(raw, utc_now()):
            continue

        LOGGER.info("Publishing queued manifest: %s", manifest)
        processed += 1
        result = publish_manifest(manifest, python, app_root)
        if result.returncode == 0:
            target = archive_manifest(manifest, done_dir)
            (target / "publish.log").write_text(result.stdout + result.stderr, encoding="utf-8")
            LOGGER.info("Published and archived to %s", target)
            continue

        failures += 1
        target = archive_manifest(manifest, failed_dir)
        (target / "publish.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        LOGGER.error("Publish failed and archived to %s", target)
    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Publish enabled Xiaohongshu note manifests from a local queue.")
    parser.add_argument("--queue-dir", default="data/post_queue")
    parser.add_argument("--done-dir", default="data/post_done")
    parser.add_argument("--failed-dir", default="data/post_failed")
    parser.add_argument("--app-root", default=".")
    parser.add_argument("--limit", type=int, default=0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    return run_queue(
        Path(args.queue_dir),
        Path(args.done_dir),
        Path(args.failed_dir),
        Path(args.app_root).resolve(),
        args.limit,
    )
