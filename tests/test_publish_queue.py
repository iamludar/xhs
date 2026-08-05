import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from xhs_monitor.publish_queue import manifest_ready, run_queue


class PublishQueueTests(unittest.TestCase):
    def test_manifest_ready_respects_enabled_and_publish_after(self):
        now = datetime(2026, 6, 26, 10, 0, tzinfo=timezone.utc)

        self.assertTrue(manifest_ready({"enabled": True}, now))
        self.assertFalse(manifest_ready({"enabled": False}, now))
        self.assertFalse(manifest_ready({"publish_after": "2026-06-26T10:01:00+00:00"}, now))
        self.assertTrue(manifest_ready({"publish_after": "2026-06-26T09:59:00+00:00"}, now))

    def test_run_queue_archives_successful_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            queue = root / "post_queue"
            done = root / "post_done"
            failed = root / "post_failed"
            item = queue / "item1"
            item.mkdir(parents=True)
            (item / "image.png").write_bytes(b"fake image")
            manifest = {
                "enabled": True,
                "images": [str(item / "image.png")],
                "title": "标题",
                "body": "正文",
                "tags": ["MBA"],
            }
            (item / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

            with patch("xhs_monitor.publish_queue.subprocess.run") as run:
                run.return_value.returncode = 0
                run.return_value.stdout = "ok"
                run.return_value.stderr = ""

                exit_code = run_queue(queue, done, failed, root)

            self.assertEqual(exit_code, 0)
            self.assertTrue((done / "item1" / "manifest.json").exists())
            self.assertTrue((done / "item1" / "publish.log").exists())
