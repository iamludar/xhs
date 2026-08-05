from __future__ import annotations

import unittest
from pathlib import Path

from xhs_monitor.extractor import (
    parse_comment_notifications,
    parse_conversation_messages,
    parse_dm_conversations,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures_inbox"


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class DmConversationParsingTests(unittest.TestCase):
    def test_parses_conversation_list(self):
        conversations = parse_dm_conversations(load_fixture("01_messages.xml"))
        by_name = {c.nickname: c for c in conversations}
        self.assertIn("测试联系人A", by_name)
        self.assertIn("测试同行B", by_name)
        a = by_name["测试联系人A"]
        self.assertEqual(a.preview, "昨天在线")
        self.assertEqual(a.time_label, "星期一")
        self.assertFalse(a.unread)

    def test_unread_marker_detected(self):
        conversations = parse_dm_conversations(load_fixture("01_messages.xml"))
        unread = [c for c in conversations if c.unread]
        self.assertTrue(unread)
        activity = next((c for c in unread if c.nickname == "活动消息"), None)
        self.assertIsNotNone(activity)
        self.assertIn("示例活动消息待领取", activity.preview)

    def test_lead_form_submission_preview_kept(self):
        conversations = parse_dm_conversations(load_fixture("01_messages.xml"))
        b = next(c for c in conversations if c.nickname == "测试联系人B")
        self.assertEqual(b.preview, "对方已提交信息")

    def test_invalid_xml(self):
        self.assertEqual(parse_dm_conversations("<broken"), [])


class ConversationMessageParsingTests(unittest.TestCase):
    def test_parses_messages(self):
        messages = parse_conversation_messages(load_fixture("02_conversation.xml"))
        self.assertGreaterEqual(len(messages), 2)
        senders = {m.sender for m in messages}
        self.assertIn("官方账号B", senders)
        sample = next(m for m in messages if m.sender == "官方账号B")
        self.assertEqual(sample.text, "示例官方消息一")


class CommentNotificationParsingTests(unittest.TestCase):
    def test_parses_notifications(self):
        notifications = parse_comment_notifications(load_fixture("03_comments_notice.xml"))
        actors = {n.actor for n in notifications}
        self.assertIn("测试用户X", actors)
        x = next(n for n in notifications if n.actor == "测试用户X")
        self.assertEqual(x.action, "评论了你的笔记")
        self.assertEqual(x.date, "07-01")
        self.assertIn("示例评论内容一", x.snippet)

    def test_relationship_captured(self):
        notifications = parse_comment_notifications(load_fixture("03_comments_notice.xml"))
        a = next(n for n in notifications if n.actor == "测试联系人A")
        self.assertEqual(a.relationship, "你的好友")
    def test_snippet_does_not_leak_into_next_item(self):
        notifications = parse_comment_notifications(load_fixture("03_comments_notice.xml"))
        a = next(n for n in notifications if n.actor == "测试联系人A")
        self.assertNotEqual(a.snippet, "测试用户X")
