import unittest

from xhs_monitor.random_browse import bounded_minutes, parse_keywords


class RandomBrowseTests(unittest.TestCase):
    def test_bounded_minutes_caps_at_thirty(self):
        self.assertEqual(bounded_minutes(0), 1)
        self.assertEqual(bounded_minutes(12), 12)
        self.assertEqual(bounded_minutes(60), 30)

    def test_parse_keywords_uses_explicit_keywords(self):
        self.assertEqual(parse_keywords("健身博主", "减脂, 力量训练，居家运动"), ["减脂", "力量训练", "居家运动"])

    def test_parse_keywords_uses_persona_preset(self):
        self.assertIn("减脂餐", parse_keywords("健身博主", None))

    def test_parse_keywords_falls_back_to_persona(self):
        self.assertEqual(parse_keywords("咖啡店探店", None), ["咖啡店探店"])


if __name__ == "__main__":
    unittest.main()
