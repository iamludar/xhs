import unittest

from xhs_monitor.mutual_follow import filter_comment_texts


class MutualFollowTests(unittest.TestCase):
    def test_filter_comment_texts_removes_controls(self):
        texts = ["评论", "全部评论", "有关必回", "互粉互赞", "发送", "展开3条回复"]

        comments = filter_comment_texts(texts, 5)

        self.assertEqual(comments, ["有关必回", "互粉互赞"])


if __name__ == "__main__":
    unittest.main()
