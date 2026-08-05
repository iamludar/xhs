from __future__ import annotations

import unittest
from pathlib import Path

from xhs_monitor.appium_client import strip_xml_declaration
from xhs_monitor.extractor import (
    classify_comment,
    classify_profile,
    extract_note_meta,
    parse_note_comments,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class NoteCommentParsingTests(unittest.TestCase):
    def test_parses_comment_blocks_from_real_fixture(self):
        comments = parse_note_comments(load_fixture("03_note_scroll_1.xml"))
        self.assertGreaterEqual(len(comments), 2)
        by_nick = {comment.nickname: comment for comment in comments}
        self.assertIn("测试用户B", by_nick)
        lan = by_nick["测试用户B"]
        self.assertIn("示例评论内容2", lan.text)
        self.assertEqual(lan.when_text, "5天前")
        self.assertEqual(lan.ip_location, "地区丁")
        xiaowang = by_nick.get("测试用户A")
        self.assertIsNotNone(xiaowang)
        self.assertEqual(xiaowang.when_text, "32分钟前")
        self.assertEqual(xiaowang.ip_location, "地区乙")

    def test_parses_merged_sources(self):
        merged = "<root>" + strip_xml_declaration(load_fixture("03_note_scroll_1.xml")) + "</root>"
        comments = parse_note_comments(merged)
        self.assertGreaterEqual(len(comments), 2)

    def test_deduplicates_identical_comments(self):
        source = load_fixture("03_note_scroll_1.xml")
        merged = "<root>" + strip_xml_declaration(source) + strip_xml_declaration(source) + "</root>"
        comments = parse_note_comments(merged)
        keys = [(comment.nickname, comment.text) for comment in comments]
        self.assertEqual(len(keys), len(set(keys)))

    def test_invalid_xml_returns_empty(self):
        self.assertEqual(parse_note_comments("<not-xml"), [])


class NoteMetaParsingTests(unittest.TestCase):
    def test_extracts_counts_and_author(self):
        meta = extract_note_meta(load_fixture("02_note_detail_top.xml"))
        self.assertEqual(meta["likes_count"], "14")
        self.assertEqual(meta["comments_count"], "119")
        self.assertEqual(meta["collects_count"], "2")
        self.assertEqual(meta["author_nickname"], "测试作者")

    def test_invalid_xml_returns_empty_meta(self):
        meta = extract_note_meta("garbage")
        self.assertEqual(meta["author_nickname"], "")


class ClassificationTests(unittest.TestCase):
    def test_customer_intent(self):
        self.assertEqual(classify_comment("请问怎么申请？费用多少"), "customer")
        self.assertEqual(classify_comment("大专能报吗，靠谱吗"), "customer")

    def test_competitor_takes_priority(self):
        self.assertEqual(classify_comment("免联考保录取，加V免费咨询"), "competitor")

    def test_neutral_comment(self):
        self.assertEqual(classify_comment("今天天气不错"), "")

    def test_profile_competitor(self):
        self.assertEqual(classify_profile("专注留学申请8年，免费咨询", []), "competitor")
        self.assertEqual(classify_profile("爱生活的普通人", [{"title": "我的日常"}]), "")
    def test_title_guess_is_not_author_nor_search_suggestion(self):
        meta = extract_note_meta(load_fixture("02_note_detail_top.xml"))
        self.assertNotEqual(meta["title_guess"], meta["author_nickname"])
        self.assertNotEqual(meta["title_guess"], "示例推荐词")

    def test_author_reply_competitor_keywords(self):
        self.assertEqual(classify_comment("具体费用戳你了哦，在陌生人消息查看"), "competitor")

    def test_profile_competitor_online_education(self):
        self.assertEqual(classify_profile("线上教育", [{"title": "一年制硕士申请"}]), "competitor")
    def test_plain_study_abroad_comment_is_not_competitor(self):
        self.assertEqual(classify_comment("我也想去留学，申请季加油"), "")