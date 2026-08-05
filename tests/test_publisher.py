import unittest
import json
import tempfile
from pathlib import Path

from xhs_monitor.publisher import (
    NoteDraft,
    confirmation_token,
    draft_from_manifest,
    format_single_field_text,
    format_tags,
    parse_csv_values,
    parse_image_paths,
)


class PublisherTests(unittest.TestCase):
    def test_format_tags_normalizes_hashes_and_commas(self):
        self.assertEqual(format_tags(parse_csv_values("澳洲留学,#防晒，美妆")), "#澳洲留学 #防晒 #美妆")

    def test_composed_body_appends_tags(self):
        draft = NoteDraft(
            images=[Path("a.jpg")],
            title="标题",
            body="正文",
            tags=["旅游", "高端美食"],
        )

        self.assertEqual(draft.composed_body, "正文\n\n#旅游 #高端美食")

    def test_single_field_text_contains_title_and_body(self):
        draft = NoteDraft(images=[Path("a.jpg")], title="标题", body="正文", tags=["tag"])

        self.assertEqual(format_single_field_text(draft), "标题\n\n正文\n\n#tag")

    def test_parse_image_paths_requires_one_image(self):
        with self.assertRaises(ValueError):
            parse_image_paths("")

        self.assertEqual(parse_image_paths("a.jpg， b.png"), [Path("a.jpg"), Path("b.png")])

    def test_confirmation_token_changes_with_content(self):
        first = NoteDraft(images=[Path("a.jpg")], title="标题", body="正文", tags=["tag"])
        second = NoteDraft(images=[Path("a.jpg")], title="标题2", body="正文", tags=["tag"])

        self.assertRegex(confirmation_token(first), r"^publish-[0-9a-f]{12}$")
        self.assertNotEqual(confirmation_token(first), confirmation_token(second))

    def test_draft_from_manifest_reads_utf8_json(self):
        payload = {
            "images": ["/tmp/图一.png"],
            "title": "澳洲回来后，我的旅行包里永远有这几样",
            "body": "防晒和补妆都不能少。",
            "tags": ["澳洲留学", "防晒"],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            draft = draft_from_manifest(path)

        self.assertEqual(draft.images, [Path("/tmp/图一.png")])
        self.assertEqual(draft.title, payload["title"])
        self.assertEqual(draft.composed_body, "防晒和补妆都不能少。\n\n#澳洲留学 #防晒")


if __name__ == "__main__":
    unittest.main()
