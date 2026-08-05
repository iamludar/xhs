from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from xhs_monitor.models import DmConversation, CommentNotification, ProfileSnapshot
from xhs_monitor.storage import CrmStore, LEAD_STAGES


class CrmStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = CrmStore(Path(self._tmp.name))
        run_id = self.store.start_recon_run(["国际硕士"], "test-device")
        self.note_id = self.store.add_recon_note(run_id, "国际硕士", {"author_nickname": "作者", "title_guess": "标题"})
        comment = type("C", (), {})()
        from xhs_monitor.models import NoteComment
        comment = NoteComment(nickname="测试线索", text="怎么申请？", when_text="1天前", ip_location="地区甲")
        self.comment_id = self.store.add_recon_comment(self.note_id, comment, "customer")
        snapshot = ProfileSnapshot(account_input="测试线索", nickname="测试线索", xhs_id="abc123")
        self.store.save_recon_lead(
            snapshot, lead_tag="customer", source_keyword="国际硕士",
            source_note_id=self.note_id, source_comment_id=self.comment_id,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_stage_column_migrated_and_updatable(self):
        lead_id = self.store.find_lead_id_by_nickname("测试线索")
        self.assertIsNotNone(lead_id)
        self.assertTrue(self.store.set_lead_stage(lead_id, "已私信"))
        self.assertFalse(self.store.set_lead_stage(lead_id, "不存在的阶段"))
        board = self.store.leads_board()
        self.assertEqual(board[0]["stage"], "已私信")

    def test_manual_event_recorded(self):
        lead_id = self.store.find_lead_id_by_nickname("测试线索")
        event_id = self.store.add_crm_event(lead_id, "manual", "已加微信，发送资料包")
        self.assertGreater(event_id, 0)
        board = self.store.leads_board()
        self.assertEqual(board[0]["events"][0]["content"], "已加微信，发送资料包")

    def test_record_inbox_matches_lead_and_flags_unread(self):
        conversations = [
            DmConversation(nickname="测试线索", preview="收到资料了，谢谢", time_label="星期一", unread=True),
            DmConversation(nickname="陌生账号", preview="你好", time_label="星期二", unread=False),
        ]
        notifications = [CommentNotification(actor="测试线索", action="评论了你的笔记", date="1天前", snippet="还想问下费用")]
        stats = self.store.record_inbox(conversations, notifications)
        self.assertEqual(stats["dms"], 2)
        self.assertEqual(stats["dm_events"], 1)
        self.assertEqual(stats["notice_events"], 1)
        board = self.store.leads_board()
        self.assertTrue(board[0]["has_unread_dm"])
        event_types = [e["event_type"] for e in board[0]["events"]]
        self.assertIn("inbound_dm", event_types)
        self.assertIn("comment_received", event_types)

    def test_record_inbox_no_duplicate_event_for_same_message(self):
        conversations = [DmConversation(nickname="测试线索", preview="同一条消息", unread=True)]
        self.store.record_inbox(conversations, [])
        stats = self.store.record_inbox(conversations, [])
        self.assertEqual(stats["dm_events"], 0)

    def test_stats_shape(self):
        stats = self.store.board_stats()
        self.assertIn("新线索", stats["stages"])
        self.assertEqual(stats["totals"]["leads"], 1)
        self.assertEqual(stats["totals"]["unread_inquiries"], 0)

    def test_lead_stages_constant(self):
        self.assertEqual(LEAD_STAGES[0], "新线索")
        self.assertIn("已加微信", LEAD_STAGES)
        self.assertEqual(len(LEAD_STAGES), 8)