import unittest
from pathlib import Path

from xhs_monitor.gallery import remote_gallery_path


class GalleryTests(unittest.TestCase):
    def test_remote_gallery_path_uses_album_directory_and_file_name(self):
        self.assertEqual(
            remote_gallery_path(Path("C:/tmp/example.png"), "/sdcard/Pictures/XHSMonitor/"),
            "/sdcard/Pictures/XHSMonitor/example.png",
        )


if __name__ == "__main__":
    unittest.main()
