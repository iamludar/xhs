from __future__ import annotations

import logging
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from .storage import LEAD_STAGES, CrmStore

LOGGER = logging.getLogger(__name__)

MUTABLE_STAGE_FIELDS = set(LEAD_STAGES)


def create_app(store: CrmStore) -> Flask:
    app = Flask(__name__)
    data_dir = Path(store.output_dir)
    profiles_dir = data_dir / "recon_profiles"

    @app.get("/")
    def index():
        return BOARD_HTML

    @app.get("/api/leads")
    def api_leads():
        return jsonify({"stages": list(LEAD_STAGES), "leads": store.leads_board()})

    @app.get("/api/stats")
    def api_stats():
        return jsonify(store.board_stats())

    @app.post("/api/leads/<int:lead_id>/stage")
    def api_set_stage(lead_id: int):
        payload = request.get_json(silent=True) or {}
        stage = str(payload.get("stage") or "").strip()
        if stage not in MUTABLE_STAGE_FIELDS:
            return jsonify({"error": f"unknown stage: {stage}"}), 400
        if not store.set_lead_stage(lead_id, stage):
            return jsonify({"error": "lead not found"}), 404
        return jsonify({"ok": True, "id": lead_id, "stage": stage})

    @app.post("/api/leads/<int:lead_id>/events")
    def api_add_event(lead_id: int):
        payload = request.get_json(silent=True) or {}
        content = str(payload.get("content") or "").strip()
        event_type = str(payload.get("event_type") or "manual").strip() or "manual"
        if event_type not in ("manual", "outbound_dm", "comment_sent"):
            return jsonify({"error": f"unknown event_type: {event_type}"}), 400
        if not content:
            return jsonify({"error": "content is required"}), 400
        event_id = store.add_crm_event(lead_id, event_type, content, source="manual")
        return jsonify({"ok": True, "event_id": event_id})

    @app.get("/profile-images/<path:filename>")
    def profile_image(filename: str):
        return send_from_directory(profiles_dir, filename)

    return app


BOARD_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>私域转化看板</title>
<style>
  body { font-family: "Microsoft YaHei", sans-serif; margin: 0; background: #f4f5f7; color: #222; }
  header { background: #1f2733; color: #fff; padding: 12px 20px; display: flex; gap: 18px; align-items: center; flex-wrap: wrap; }
  header h1 { font-size: 17px; margin: 0; }
  .stat { font-size: 13px; opacity: .85; }
  .stat b { color: #ffd666; font-size: 15px; }
  .badge-unread { background: #ff4d4f; color: #fff; border-radius: 10px; padding: 2px 9px; font-size: 12px; }
  #refresh { margin-left: auto; background: #3b82f6; border: 0; color: #fff; padding: 6px 14px; border-radius: 6px; cursor: pointer; }
  .board { display: flex; gap: 10px; padding: 14px; overflow-x: auto; align-items: flex-start; }
  .column { background: #e9ebef; border-radius: 8px; min-width: 240px; max-width: 260px; flex: 0 0 auto; }
  .column h2 { font-size: 13px; margin: 0; padding: 9px 10px; display: flex; justify-content: space-between; }
  .column h2 .count { color: #666; }
  .cards { padding: 0 8px 8px; display: flex; flex-direction: column; gap: 8px; min-height: 30px; }
  .card { background: #fff; border-radius: 7px; padding: 9px 10px; box-shadow: 0 1px 2px rgba(0,0,0,.08); font-size: 12px; }
  .card .nick { font-weight: 700; font-size: 13px; }
  .card .meta { color: #777; margin-top: 3px; line-height: 1.5; word-break: break-all; }
  .tag { display: inline-block; border-radius: 4px; padding: 1px 6px; font-size: 11px; margin-left: 5px; }
  .tag.customer { background: #e6f4ff; color: #1677ff; }
  .tag.competitor { background: #fff1f0; color: #cf1322; }
  .tag.unread { background: #ff4d4f; color: #fff; }
  .events { margin-top: 6px; border-top: 1px dashed #ddd; padding-top: 5px; color: #444; }
  .events div { margin: 2px 0; }
  .events .t { color: #999; font-size: 11px; }
  select { margin-top: 6px; width: 100%; padding: 3px; font-size: 12px; }
  .card .ops { margin-top: 5px; display: flex; gap: 6px; }
  .card .ops button { flex: 1; font-size: 11px; padding: 3px 0; border: 1px solid #ccc; background: #fafafa; border-radius: 4px; cursor: pointer; }
  .card img { max-width: 100%; border-radius: 4px; margin-top: 5px; }
  section.competitors { padding: 0 14px 20px; }
  section.competitors h2 { font-size: 14px; }
  .comp-row { display: flex; gap: 10px; flex-wrap: wrap; }
</style>
</head>
<body>
<header>
  <h1>私域转化看板</h1>
  <span class="stat">笔记 <b id="s-notes">0</b></span>
  <span class="stat">评论 <b id="s-comments">0</b></span>
  <span class="stat">线索 <b id="s-leads">0</b></span>
  <span class="stat" id="s-unread-wrap" style="display:none"><span class="badge-unread">新咨询 <b id="s-unread">0</b></span></span>
  <button id="refresh" onclick="load()">刷新</button>
</header>
<div class="board" id="board"></div>
<section class="competitors">
  <h2>同行监控（不进漏斗）</h2>
  <div class="comp-row" id="competitors"></div>
</section>
<script>
let STAGES = [];
async function load() {
  const [leadsRes, statsRes] = await Promise.all([fetch('/api/leads'), fetch('/api/stats')]);
  const leadsData = await leadsRes.json();
  const stats = await statsRes.json();
  STAGES = leadsData.stages;
  document.getElementById('s-notes').textContent = stats.totals.notes;
  document.getElementById('s-comments').textContent = stats.totals.comments;
  document.getElementById('s-leads').textContent = stats.totals.leads;
  document.getElementById('s-unread').textContent = stats.totals.unread_inquiries;
  document.getElementById('s-unread-wrap').style.display = stats.totals.unread_inquiries ? '' : 'none';
  render(leadsData.leads);
}
function esc(s) { return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function cardHtml(lead) {
  const events = (lead.events || []).slice(-4).map(e =>
    '<div><span class="t">[' + esc(e.event_type) + (e.source === 'auto' ? '·自动' : '') + ']</span> ' + esc(e.content).slice(0, 60) + '</div>').join('');
  const shot = lead.screenshot_path ? '<a href="/profile-images/' + esc(lead.screenshot_path.split('recon_profiles/').pop()) + '" target="_blank">截图</a>' : '';
  return '<div class="card">' +
    '<span class="nick">' + esc(lead.nickname) + '</span>' +
    '<span class="tag ' + esc(lead.lead_tag) + '">' + (lead.lead_tag === 'customer' ? '客户' : lead.lead_tag === 'competitor' ? '同行' : '') + '</span>' +
    (lead.has_unread_dm ? '<span class="tag unread">未读私信</span>' : '') +
    '<div class="meta">小红书号: ' + esc(lead.xhs_id || '-') + ' | 粉丝: ' + esc(lead.followers_count || '-') +
    '<br>来源: ' + esc(lead.source_keyword || '-') + (lead.source_comment ? ' | 评论: ' + esc(lead.source_comment).slice(0, 30) : '') +
    (lead.bio ? '<br>简介: ' + esc(lead.bio).slice(0, 40) : '') + '</div>' +
    (events ? '<div class="events">' + events + '</div>' : '') +
    '<select onchange="setStage(' + lead.id + ', this.value)">' +
      STAGES.map(s => '<option value="' + esc(s) + '"' + (s === lead.stage ? ' selected' : '') + '>' + esc(s) + '</option>').join('') +
    '</select>' +
    '<div class="ops"><button onclick="addEvent(' + lead.id + ')">补录动态</button>' + (shot ? '<button onclick="window.open(this.dataset.u)" data-u="/profile-images/' + esc(lead.screenshot_path.split('recon_profiles/').pop()) + '">截图</button>' : '') + '</div>' +
    '</div>';
}
function render(leads) {
  const board = document.getElementById('board');
  board.innerHTML = '';
  const funnel = leads.filter(l => l.lead_tag !== 'competitor');
  const competitors = leads.filter(l => l.lead_tag === 'competitor');
  for (const stage of STAGES) {
    const items = funnel.filter(l => l.stage === stage);
    const col = document.createElement('div');
    col.className = 'column';
    col.innerHTML = '<h2>' + esc(stage) + ' <span class="count">' + items.length + '</span></h2><div class="cards">' +
      items.map(cardHtml).join('') + '</div>';
    board.appendChild(col);
  }
  document.getElementById('competitors').innerHTML = competitors.map(cardHtml).join('') || '<span style="color:#999;font-size:12px">暂无</span>';
}
async function setStage(id, stage) {
  await fetch('/api/leads/' + id + '/stage', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({stage}) });
  load();
}
async function addEvent(id) {
  const content = prompt('补录这条线索的动态（如：已私信、已加微信、电话沟通中...）');
  if (!content) return;
  await fetch('/api/leads/' + id + '/events', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({content}) });
  load();
}
load();
setInterval(load, 60000);
</script>
</body>
</html>
"""