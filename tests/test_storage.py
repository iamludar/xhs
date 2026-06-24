import tempfile
import unittest
from pathlib import Path

from xhs_monitor.models import ProfileSnapshot, SelfMetricsSnapshot
from xhs_monitor.storage import SnapshotStore


class StorageTests(unittest.TestCase):
    def test_store_records_changes_after_first_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            store = SnapshotStore(output_dir)

            first = ProfileSnapshot(account_input="alice", nickname="Alice", followers_count="1")
            self.assertEqual(store.save(first), [])

            second = ProfileSnapshot(account_input="alice", nickname="Alice", followers_count="2")
            changes = store.save(second)

            self.assertEqual(len(changes), 1)
            self.assertEqual(changes[0]["field_name"], "followers_count")
            self.assertEqual(changes[0]["old_value"], "1")
            self.assertEqual(changes[0]["new_value"], "2")
            self.assertTrue((output_dir / "latest_profiles.csv").exists())

    def test_store_records_self_metric_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            store = SnapshotStore(output_dir)

            first = SelfMetricsSnapshot(following_count="10", followers_count="20", comments_count="3", favorites_count="4")
            self.assertEqual(store.save_self_metrics(first), [])

            second = SelfMetricsSnapshot(following_count="10", followers_count="21", comments_count="3", favorites_count="5")
            changes = store.save_self_metrics(second)

            self.assertEqual(
                [(change["field_name"], change["old_value"], change["new_value"]) for change in changes],
                [("followers_count", "20", "21"), ("favorites_count", "4", "5")],
            )
            self.assertTrue((output_dir / "latest_self_metrics.csv").exists())


if __name__ == "__main__":
    unittest.main()
