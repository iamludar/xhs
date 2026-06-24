import unittest

from xhs_monitor.extractor import parse_profile_source, parse_self_metrics_source


class ExtractorTests(unittest.TestCase):
    def test_parse_profile_source_extracts_profile_fields(self):
        source = """
        <hierarchy>
          <node text="Alice" />
          <node text="小红书号：alice_123" />
          <node text="记录日常生活" />
          <node text="88 关注" />
          <node text="1.2万 粉丝" />
          <node text="3.4万 获赞与收藏" />
          <node text="今天的穿搭分享" />
        </hierarchy>
        """

        snapshot = parse_profile_source("alice_123", source)

        self.assertEqual(snapshot.nickname, "Alice")
        self.assertEqual(snapshot.xhs_id, "alice_123")
        self.assertEqual(snapshot.bio, "记录日常生活")
        self.assertEqual(snapshot.following_count, "88")
        self.assertEqual(snapshot.followers_count, "1.2万")
        self.assertEqual(snapshot.likes_collects_count, "3.4万")
        self.assertIn({"title": "今天的穿搭分享"}, snapshot.recent_notes)

    def test_parse_self_metrics_source_extracts_counts(self):
        source = """
        <hierarchy>
          <node text="88 关注" />
          <node text="1.2w 粉丝" />
          <node text="34 评论" />
          <node text="56 收藏" />
        </hierarchy>
        """

        snapshot = parse_self_metrics_source(source)

        self.assertEqual(snapshot.following_count, "88")
        self.assertEqual(snapshot.followers_count, "1.2w")
        self.assertEqual(snapshot.comments_count, "34")
        self.assertEqual(snapshot.favorites_count, "56")


if __name__ == "__main__":
    unittest.main()
