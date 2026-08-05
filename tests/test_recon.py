from __future__ import annotations

import argparse
import unittest

from xhs_monitor.recon import ReconAssistant, build_settings, DEFAULT_RECON_KEYWORDS


def make_args(**overrides):
    defaults = dict(
        keywords=None,
        max_minutes=30,
        max_notes_per_keyword=5,
        max_comments_per_note=30,
        max_profile_visits=10,
    )
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


class BuildSettingsTests(unittest.TestCase):
    def test_defaults_use_builtin_keywords(self):
        settings = build_settings(make_args())
        self.assertEqual(settings.keywords, DEFAULT_RECON_KEYWORDS[:3])
        self.assertEqual(settings.max_seconds, 30 * 60)

    def test_keyword_list_caps_at_three_and_handles_chinese_comma(self):
        settings = build_settings(make_args(keywords="免联考硕士，国际硕士,一年制硕士,水硕"))
        self.assertEqual(settings.keywords, ["免联考硕士", "国际硕士", "一年制硕士"])

    def test_limits_are_clamped(self):
        settings = build_settings(
            make_args(max_minutes=99, max_notes_per_keyword=50, max_comments_per_note=999, max_profile_visits=99)
        )
        self.assertEqual(settings.max_minutes, 30)
        self.assertEqual(settings.max_notes_per_keyword, 10)
        self.assertEqual(settings.max_comments_per_note, 60)
        self.assertEqual(settings.max_profile_visits, 20)

    def test_empty_keywords_fall_back_to_defaults(self):
        settings = build_settings(make_args(keywords=" , ，"))
        self.assertEqual(settings.keywords, DEFAULT_RECON_KEYWORDS[:3])


class XpathLiteralTests(unittest.TestCase):
    def test_plain_value(self):
        self.assertEqual(ReconAssistant._xpath_literal("蓝咖"), "'蓝咖'")

    def test_value_with_single_quote(self):
        self.assertEqual(ReconAssistant._xpath_literal("it's"), '"it\'s"')

    def test_value_with_both_quotes_uses_concat(self):
        literal = ReconAssistant._xpath_literal("a'b\"c")
        self.assertTrue(literal.startswith("concat("))

class TagCommentTests(unittest.TestCase):
    def test_note_author_is_competitor(self):
        from xhs_monitor.recon import tag_comment

        self.assertEqual(tag_comment("具体费用戳你了哦", "高顿在职硕博咨询", "高顿在职硕博咨询"), "competitor")

    def test_regular_comment_falls_through_to_classifier(self):
        from xhs_monitor.recon import tag_comment

        self.assertEqual(tag_comment("怎么申请？", "小明", "某作者"), "customer")
        self.assertEqual(tag_comment("路过看看", "小明", "某作者"), "")