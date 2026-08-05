from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from xhs_monitor.dashboard import create_app
from xhs_monitor.models import NoteComment, ProfileSnapshot
from xhs_monitor.storage import CrmStore


class DashboardApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = CrmStore(Path(self._tmp.name))
        run_id = self.store.start_recon_run(["国际硕士"], "test-device")
        note_id = self.store.add_recon_note(run_id, "国际硕士", {"author_nickname": "作者", "title_guess": "标题"})
        comment = NoteComment(nickname="客户甲", text="费用多少？")
        comment_id = self.store.add_recon_comment(note_id, comment, "customer")
        self.store.save_recon_lead(
            ProfileSnapshot(account_input="客户甲", nickname="客户甲", xhs_id="id1"),
            lead_tag="customer", source_keyword="国际硕士",
            source_note_id=note_id, source_comment_id=comment_id,
        )
        self.store.save_recon_lead(
            ProfileSnapshot(account_input="同行乙", nickname="同行乙", xhs_id="id2"),
            lead_tag="competitor", source_keyword="国际硕士",
            source_note_id=note_id, source_comment_id=comment_id,
        )
        self.app = create_app(self.store)
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def test_index_serves_board(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"\xe7\xa7\x81\xe5\x9f\x9f\xe8\xbd\xac\xe5\x8c\x96\xe7\x9c\x8b\xe6\x9d\xbf", response.data)

    def test_leads_endpoint(self):
        data = json.loads(self.client.get("/api/leads").data)
        self.assertEqual(len(data["stages"]), 8)
        self.assertEqual(len(data["leads"]), 2)
        customer = next(l for l in data["leads"] if l["lead_tag"] == "customer")
        self.assertEqual(customer["stage"], "新线索")
        self.assertEqual(customer["source_keyword"], "国际硕士")

    def test_stage_update(self):
        lead_id = self.store.find_lead_id_by_nickname("客户甲")
        response = self.client.post(f"/api/leads/{lead_id}/stage", json={"stage": "已回复"})
        self.assertEqual(response.status_code, 200)
        data = json.loads(self.client.get("/api/leads").data)
        customer = next(l for l in data["leads"] if l["nickname"] == "客户甲")
        self.assertEqual(customer["stage"], "已回复")

    def test_stage_update_rejects_unknown(self):
        lead_id = self.store.find_lead_id_by_nickname("客户甲")
        response = self.client.post(f"/api/leads/{lead_id}/stage", json={"stage": "乱写的"})
        self.assertEqual(response.status_code, 400)

    def test_manual_event_endpoint(self):
        lead_id = self.store.find_lead_id_by_nickname("客户甲")
        response = self.client.post(f"/api/leads/{lead_id}/events", json={"content": "已发送择校资料"})
        self.assertEqual(response.status_code, 200)
        data = json.loads(self.client.get("/api/leads").data)
        customer = next(l for l in data["leads"] if l["nickname"] == "客户甲")
        self.assertEqual(customer["events"][-1]["content"], "已发送择校资料")

    def test_stats_endpoint(self):
        data = json.loads(self.client.get("/api/stats").data)
        self.assertEqual(data["totals"]["leads"], 2)
        self.assertEqual(data["totals"]["competitors"], 1)