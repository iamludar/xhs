from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from xhs_monitor.models import NoteComment, ProfileSnapshot
from xhs_monitor.storage import ReconStore, RECON_LEADS_CSV_COLUMNS


class ReconStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ReconStore(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_run_lifecycle_and_note_dedup(self):
        run_id = self.store.start_recon_run(["国际硕士"], "20a22a590707")
        meta = {"author_nickname": "某机构", "title_guess": "一年制硕士分享", "likes_count": "14", "comments_count": "119"}
        note_id = self.store.add_recon_note(run_id, "国际硕士", meta)
        self.assertIsNotNone(note_id)
        self.assertIsNone(self.store.add_recon_note(run_id, "国际硕士", meta))
        self.store.finish_recon_run(run_id, 1, 0, 0)

    def test_comments_and_lead_export(self):
        run_id = self.store.start_recon_run(["国际硕士"], "20a22a590707")
        note_id = self.store.add_recon_note(
            run_id, "国际硕士", {"author_nickname": "作者A", "title_guess": "标题A"}
        )
        comment = NoteComment(nickname="意向用户", text="怎么申请？费用多少", when_text="5天前", ip_location="四川", likes="3")
        comment_id = self.store.add_recon_comment(note_id, comment, "customer")
        self.assertGreater(comment_id, 0)

        snapshot = ProfileSnapshot(
            account_input="意向用户",
            nickname="意向用户",
            xhs_id="user123",
            bio="想提升学历",
            followers_count="50",
            following_count="100",
            likes_collects_count="20",
            recent_notes=[{"title": "日常"}],
        )
        created = self.store.save_recon_lead(
            snapshot,
            lead_tag="customer",
            source_keyword="国际硕士",
            source_note_id=note_id,
            source_comment_id=comment_id,
            screenshot_path="/tmp/x.png",
        )
        self.assertTrue(created)
        self.assertFalse(
            self.store.save_recon_lead(
                snapshot, lead_tag="customer", source_keyword="国际硕士",
                source_note_id=note_id, source_comment_id=comment_id,
            )
        )

        self.store.export_recon_leads_csv()
        lines = self.store.leads_csv_path.read_text(encoding="utf-8-sig").strip().splitlines()
        self.assertEqual(lines[0], ",".join(RECON_LEADS_CSV_COLUMNS))
        self.assertEqual(len(lines), 2)
        row = lines[1]
        for expected in ("意向用户", "user123", "customer", "国际硕士", "标题A", "怎么申请？费用多少"):
            self.assertIn(expected, row)