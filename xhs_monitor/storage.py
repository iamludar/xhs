from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import ProfileSnapshot, SelfMetricsSnapshot


class SnapshotStore:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.output_dir / "xhs_monitor.sqlite3"
        self.csv_path = self.output_dir / "latest_profiles.csv"
        self.self_metrics_csv_path = self.output_dir / "latest_self_metrics.csv"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_input TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    profile_url TEXT,
                    xhs_id TEXT,
                    nickname TEXT,
                    bio TEXT,
                    following_count TEXT,
                    followers_count TEXT,
                    likes_collects_count TEXT,
                    recent_notes_json TEXT NOT NULL,
                    raw_texts_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS changes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_input TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    old_value TEXT,
                    new_value TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS self_metric_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_input TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    following_count TEXT,
                    followers_count TEXT,
                    comments_count TEXT,
                    favorites_count TEXT,
                    raw_texts_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS self_metric_changes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_input TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    old_value TEXT,
                    new_value TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_snapshots_account_time ON snapshots(account_input, captured_at)"
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_self_metric_snapshots_account_time
                ON self_metric_snapshots(account_input, captured_at)
                """
            )

    def latest_snapshot(self, account_input: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM snapshots
                WHERE account_input = ?
                ORDER BY captured_at DESC, id DESC
                LIMIT 1
                """,
                (account_input,),
            ).fetchone()
        if row is None:
            return None
        return {
            "profile_url": row["profile_url"] or "",
            "xhs_id": row["xhs_id"] or "",
            "nickname": row["nickname"] or "",
            "bio": row["bio"] or "",
            "following_count": row["following_count"] or "",
            "followers_count": row["followers_count"] or "",
            "likes_collects_count": row["likes_collects_count"] or "",
            "recent_notes": json.loads(row["recent_notes_json"] or "[]"),
        }

    def save(self, snapshot: ProfileSnapshot) -> list[dict[str, str]]:
        old = self.latest_snapshot(snapshot.account_input)
        new = snapshot.comparable_fields()
        changes = diff_snapshot(old, new)

        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO snapshots (
                    account_input, captured_at, profile_url, xhs_id, nickname, bio,
                    following_count, followers_count, likes_collects_count,
                    recent_notes_json, raw_texts_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.account_input,
                    snapshot.captured_at,
                    snapshot.profile_url,
                    snapshot.xhs_id,
                    snapshot.nickname,
                    snapshot.bio,
                    snapshot.following_count,
                    snapshot.followers_count,
                    snapshot.likes_collects_count,
                    json.dumps(snapshot.recent_notes, ensure_ascii=False),
                    json.dumps(snapshot.raw_texts, ensure_ascii=False),
                ),
            )
            for change in changes:
                conn.execute(
                    """
                    INSERT INTO changes (account_input, captured_at, field_name, old_value, new_value)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot.account_input,
                        snapshot.captured_at,
                        change["field_name"],
                        change["old_value"],
                        change["new_value"],
                    ),
                )

        self.export_latest_csv()
        return changes

    def latest_self_metrics(self, account_input: str = "self") -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM self_metric_snapshots
                WHERE account_input = ?
                ORDER BY captured_at DESC, id DESC
                LIMIT 1
                """,
                (account_input,),
            ).fetchone()
        if row is None:
            return None
        return {
            "following_count": row["following_count"] or "",
            "followers_count": row["followers_count"] or "",
            "comments_count": row["comments_count"] or "",
            "favorites_count": row["favorites_count"] or "",
        }

    def save_self_metrics(self, snapshot: SelfMetricsSnapshot) -> list[dict[str, str]]:
        old = self.latest_self_metrics(snapshot.account_input)
        new = snapshot.comparable_fields()
        changes = diff_snapshot(old, new)

        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO self_metric_snapshots (
                    account_input, captured_at, following_count, followers_count,
                    comments_count, favorites_count, raw_texts_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.account_input,
                    snapshot.captured_at,
                    snapshot.following_count,
                    snapshot.followers_count,
                    snapshot.comments_count,
                    snapshot.favorites_count,
                    json.dumps(snapshot.raw_texts, ensure_ascii=False),
                ),
            )
            for change in changes:
                conn.execute(
                    """
                    INSERT INTO self_metric_changes (account_input, captured_at, field_name, old_value, new_value)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot.account_input,
                        snapshot.captured_at,
                        change["field_name"],
                        change["old_value"],
                        change["new_value"],
                    ),
                )

        self.export_latest_self_metrics_csv()
        return changes

    def export_latest_csv(self) -> None:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT s.*
                FROM snapshots s
                JOIN (
                    SELECT account_input, MAX(id) AS max_id
                    FROM snapshots
                    GROUP BY account_input
                ) latest ON latest.max_id = s.id
                ORDER BY s.account_input
                """
            ).fetchall()

        try:
            handle = self.csv_path.open("w", newline="", encoding="utf-8-sig")
        except PermissionError:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            fallback_path = self.output_dir / f"latest_profiles_{timestamp}.csv"
            handle = fallback_path.open("w", newline="", encoding="utf-8-sig")

        with handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "account_input",
                    "captured_at",
                    "profile_url",
                    "xhs_id",
                    "nickname",
                    "bio",
                    "following_count",
                    "followers_count",
                    "likes_collects_count",
                    "recent_notes",
                ],
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        "account_input": row["account_input"],
                        "captured_at": row["captured_at"],
                        "profile_url": row["profile_url"] or "",
                        "xhs_id": row["xhs_id"] or "",
                        "nickname": row["nickname"] or "",
                        "bio": row["bio"] or "",
                        "following_count": row["following_count"] or "",
                        "followers_count": row["followers_count"] or "",
                        "likes_collects_count": row["likes_collects_count"] or "",
                        "recent_notes": row["recent_notes_json"],
                    }
                )

    def export_latest_self_metrics_csv(self) -> None:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT s.*
                FROM self_metric_snapshots s
                JOIN (
                    SELECT account_input, MAX(id) AS max_id
                    FROM self_metric_snapshots
                    GROUP BY account_input
                ) latest ON latest.max_id = s.id
                ORDER BY s.account_input
                """
            ).fetchall()

        try:
            handle = self.self_metrics_csv_path.open("w", newline="", encoding="utf-8-sig")
        except PermissionError:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            fallback_path = self.output_dir / f"latest_self_metrics_{timestamp}.csv"
            handle = fallback_path.open("w", newline="", encoding="utf-8-sig")

        with handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "account_input",
                    "captured_at",
                    "following_count",
                    "followers_count",
                    "comments_count",
                    "favorites_count",
                ],
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        "account_input": row["account_input"],
                        "captured_at": row["captured_at"],
                        "following_count": row["following_count"] or "",
                        "followers_count": row["followers_count"] or "",
                        "comments_count": row["comments_count"] or "",
                        "favorites_count": row["favorites_count"] or "",
                    }
                )


def diff_snapshot(old: dict[str, Any] | None, new: dict[str, Any]) -> list[dict[str, str]]:
    if old is None:
        return []

    changes: list[dict[str, str]] = []
    for field_name, new_value in new.items():
        old_value = old.get(field_name)
        if old_value != new_value:
            changes.append(
                {
                    "field_name": field_name,
                    "old_value": json.dumps(old_value, ensure_ascii=False) if not isinstance(old_value, str) else old_value,
                    "new_value": json.dumps(new_value, ensure_ascii=False) if not isinstance(new_value, str) else new_value,
                }
            )
    return changes


RECON_LEADS_CSV_COLUMNS = (
    "昵称",
    "小红书号",
    "意向标签",
    "粉丝数",
    "简介",
    "来源关键词",
    "来源笔记",
    "评论内容",
    "截图",
    "采集时间",
)


class ReconStore(SnapshotStore):
    """SQLite persistence for the recon pipeline (notes, comments, leads)."""

    def _init_db(self) -> None:
        super()._init_db()
        with self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recon_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    keywords_json TEXT NOT NULL,
                    device TEXT,
                    notes_count INTEGER DEFAULT 0,
                    comments_count INTEGER DEFAULT 0,
                    leads_count INTEGER DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recon_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,
                    keyword TEXT NOT NULL,
                    title TEXT,
                    author_nickname TEXT,
                    likes_count TEXT,
                    comments_count TEXT,
                    captured_at TEXT NOT NULL,
                    UNIQUE(author_nickname, title)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recon_comments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_id INTEGER NOT NULL,
                    nickname TEXT NOT NULL,
                    comment_text TEXT,
                    when_text TEXT,
                    ip_location TEXT,
                    likes TEXT,
                    intent_tag TEXT,
                    captured_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recon_leads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nickname TEXT NOT NULL,
                    xhs_id TEXT,
                    bio TEXT,
                    followers_count TEXT,
                    following_count TEXT,
                    likes_collects_count TEXT,
                    recent_notes_json TEXT,
                    screenshot_path TEXT,
                    lead_tag TEXT,
                    source_keyword TEXT,
                    source_note_id INTEGER,
                    source_comment_id INTEGER,
                    captured_at TEXT NOT NULL,
                    UNIQUE(nickname, xhs_id)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_recon_comments_note ON recon_comments(note_id)"
            )

    @property
    def leads_csv_path(self) -> Path:
        return self.output_dir / "latest_recon_leads.csv"

    def start_recon_run(self, keywords: list[str], device: str) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                "INSERT INTO recon_runs (started_at, keywords_json, device) VALUES (?, ?, ?)",
                (
                    datetime.now(timezone.utc).isoformat(),
                    json.dumps(keywords, ensure_ascii=False),
                    device,
                ),
            )
            return int(cursor.lastrowid)

    def finish_recon_run(self, run_id: int, notes_count: int, comments_count: int, leads_count: int) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE recon_runs
                SET finished_at = ?, notes_count = ?, comments_count = ?, leads_count = ?
                WHERE id = ?
                """,
                (datetime.now(timezone.utc).isoformat(), notes_count, comments_count, leads_count, run_id),
            )

    def note_exists(self, author_nickname: str, title: str) -> bool:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT id FROM recon_notes WHERE author_nickname = ? AND title = ?",
                (author_nickname, title),
            ).fetchone()
        return row is not None

    def add_recon_note(
        self,
        run_id: int,
        keyword: str,
        meta: dict[str, str],
    ) -> int | None:
        author = meta.get("author_nickname") or ""
        title = meta.get("title_guess") or ""
        if not author and not title:
            return None
        if self.note_exists(author, title):
            return None
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recon_notes (
                    run_id, keyword, title, author_nickname, likes_count, comments_count, captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    keyword,
                    title,
                    author,
                    meta.get("likes_count") or "",
                    meta.get("comments_count") or "",
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            return int(cursor.lastrowid)

    def add_recon_comment(self, note_id: int, comment, intent_tag: str) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recon_comments (
                    note_id, nickname, comment_text, when_text, ip_location, likes, intent_tag, captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    note_id,
                    comment.nickname,
                    comment.text,
                    comment.when_text,
                    comment.ip_location,
                    comment.likes,
                    intent_tag,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            return int(cursor.lastrowid)

    def lead_exists(self, nickname: str, xhs_id: str) -> bool:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT id FROM recon_leads WHERE nickname = ? AND xhs_id = ?",
                (nickname, xhs_id or ""),
            ).fetchone()
        return row is not None

    def save_recon_lead(
        self,
        snapshot,
        lead_tag: str,
        source_keyword: str,
        source_note_id: int | None,
        source_comment_id: int | None,
        screenshot_path: str = "",
    ) -> bool:
        """Insert a lead once; returns True when newly stored."""
        if self.lead_exists(snapshot.nickname, snapshot.xhs_id):
            return False
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO recon_leads (
                    nickname, xhs_id, bio, followers_count, following_count, likes_collects_count,
                    recent_notes_json, screenshot_path, lead_tag,
                    source_keyword, source_note_id, source_comment_id, captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.nickname,
                    snapshot.xhs_id or "",
                    snapshot.bio,
                    snapshot.followers_count,
                    snapshot.following_count,
                    snapshot.likes_collects_count,
                    json.dumps(snapshot.recent_notes, ensure_ascii=False),
                    screenshot_path,
                    lead_tag,
                    source_keyword,
                    source_note_id,
                    source_comment_id,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        return True

    def export_recon_leads_csv(self) -> None:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    leads.nickname AS nickname,
                    leads.xhs_id AS xhs_id,
                    leads.lead_tag AS lead_tag,
                    leads.followers_count AS followers_count,
                    leads.bio AS bio,
                    leads.source_keyword AS source_keyword,
                    notes.title AS note_title,
                    comments.comment_text AS comment_text,
                    leads.screenshot_path AS screenshot_path,
                    leads.captured_at AS captured_at
                FROM recon_leads AS leads
                LEFT JOIN recon_comments AS comments ON comments.id = leads.source_comment_id
                LEFT JOIN recon_notes AS notes ON notes.id = leads.source_note_id
                ORDER BY leads.id
                """
            ).fetchall()

        with self.leads_csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(RECON_LEADS_CSV_COLUMNS)
            for row in rows:
                writer.writerow(
                    [
                        row["nickname"] or "",
                        row["xhs_id"] or "",
                        row["lead_tag"] or "",
                        row["followers_count"] or "",
                        row["bio"] or "",
                        row["source_keyword"] or "",
                        row["note_title"] or "",
                        row["comment_text"] or "",
                        row["screenshot_path"] or "",
                        row["captured_at"] or "",
                    ]
                )


LEAD_STAGES = (
    "新线索",
    "已互动",
    "已私信",
    "已回复",
    "已加微信",
    "咨询中",
    "已成交",
    "已流失",
)


class CrmStore(ReconStore):
    """Adds follow-up stage tracking, manual/auto touchpoint events and inbox records."""

    def _init_db(self) -> None:
        super()._init_db()
        with self._connection() as conn:
            for column, definition in (
                ("stage", "TEXT DEFAULT '新线索'"),
                ("owner_account", "TEXT DEFAULT ''"),
                ("notes", "TEXT DEFAULT ''"),
            ):
                try:
                    conn.execute(f"ALTER TABLE recon_leads ADD COLUMN {column} {definition}")
                except sqlite3.OperationalError:
                    pass
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS crm_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lead_id INTEGER,
                    event_type TEXT NOT NULL,
                    actor_nickname TEXT,
                    content TEXT,
                    source TEXT DEFAULT 'manual',
                    captured_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS inbox_dms (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contact_nickname TEXT NOT NULL UNIQUE,
                    last_message TEXT,
                    time_label TEXT,
                    unread INTEGER DEFAULT 0,
                    matched_lead_id INTEGER,
                    captured_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS inbox_notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_nickname TEXT NOT NULL,
                    relationship TEXT,
                    action TEXT,
                    date_label TEXT,
                    snippet TEXT,
                    captured_at TEXT NOT NULL,
                    UNIQUE(actor_nickname, action, date_label, snippet)
                )
                """
            )

    def find_lead_id_by_nickname(self, nickname: str) -> int | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT id FROM recon_leads WHERE nickname = ? ORDER BY id LIMIT 1", (nickname,)
            ).fetchone()
        return int(row["id"]) if row else None

    def set_lead_stage(self, lead_id: int, stage: str) -> bool:
        if stage not in LEAD_STAGES:
            return False
        with self._connection() as conn:
            cursor = conn.execute("UPDATE recon_leads SET stage = ? WHERE id = ?", (stage, lead_id))
            return cursor.rowcount > 0

    def update_lead_notes(self, lead_id: int, notes: str, owner_account: str | None = None) -> bool:
        with self._connection() as conn:
            if owner_account is None:
                cursor = conn.execute("UPDATE recon_leads SET notes = ? WHERE id = ?", (notes, lead_id))
            else:
                cursor = conn.execute(
                    "UPDATE recon_leads SET notes = ?, owner_account = ? WHERE id = ?",
                    (notes, owner_account, lead_id),
                )
            return cursor.rowcount > 0

    def add_crm_event(
        self,
        lead_id: int | None,
        event_type: str,
        content: str,
        actor_nickname: str = "",
        source: str = "manual",
    ) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO crm_events (lead_id, event_type, actor_nickname, content, source, captured_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (lead_id, event_type, actor_nickname, content, source, datetime.now(timezone.utc).isoformat()),
            )
            return int(cursor.lastrowid)

    def record_inbox(self, conversations, notifications) -> dict[str, int]:
        """Persist scraped inbox data; link to leads by nickname and emit auto events."""
        stats = {"dms": 0, "dm_events": 0, "notifications": 0, "notice_events": 0}
        pending_events: list[tuple[int, str, str, str]] = []

        for conversation in conversations:
            lead_id = self.find_lead_id_by_nickname(conversation.nickname)
            with self._connection() as conn:
                existing = conn.execute(
                    "SELECT last_message FROM inbox_dms WHERE contact_nickname = ?",
                    (conversation.nickname,),
                ).fetchone()
                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO inbox_dms (contact_nickname, last_message, time_label, unread, matched_lead_id, captured_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            conversation.nickname,
                            conversation.preview,
                            conversation.time_label,
                            1 if conversation.unread else 0,
                            lead_id,
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
                    stats["dms"] += 1
                else:
                    conn.execute(
                        """
                        UPDATE inbox_dms
                        SET last_message = ?, time_label = ?, unread = ?, matched_lead_id = ?, captured_at = ?
                        WHERE contact_nickname = ?
                        """,
                        (
                            conversation.preview,
                            conversation.time_label,
                            1 if conversation.unread else 0,
                            lead_id,
                            datetime.now(timezone.utc).isoformat(),
                            conversation.nickname,
                        ),
                    )
                is_new_message = existing is None or (existing["last_message"] or "") != conversation.preview
            if lead_id is not None and conversation.preview and is_new_message:
                pending_events.append((lead_id, "inbound_dm", conversation.preview, conversation.nickname))
                stats["dm_events"] += 1

        for notice in notifications:
            inserted = False
            with self._connection() as conn:
                try:
                    conn.execute(
                        """
                        INSERT INTO inbox_notifications (actor_nickname, relationship, action, date_label, snippet, captured_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            notice.actor,
                            notice.relationship,
                            notice.action,
                            notice.date,
                            notice.snippet,
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
                    inserted = True
                except sqlite3.IntegrityError:
                    inserted = False
            if not inserted:
                continue
            stats["notifications"] += 1
            lead_id = self.find_lead_id_by_nickname(notice.actor)
            if lead_id is not None:
                pending_events.append((lead_id, "comment_received", notice.snippet or notice.action, notice.actor))
                stats["notice_events"] += 1

        for lead_id, event_type, content, actor in pending_events:
            self.add_crm_event(lead_id, event_type, content, actor_nickname=actor, source="auto")
        return stats

    def leads_board(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            leads = conn.execute(
                """
                SELECT id, nickname, xhs_id, bio, followers_count, lead_tag, stage, owner_account, notes,
                       source_keyword, source_note_id, source_comment_id, screenshot_path, captured_at
                FROM recon_leads ORDER BY id
                """
            ).fetchall()
            notes_rows = conn.execute("SELECT id, title, author_nickname FROM recon_notes").fetchall()
            comments_rows = conn.execute(
                "SELECT id, comment_text FROM recon_comments"
            ).fetchall()
            events_rows = conn.execute(
                """
                SELECT lead_id, event_type, actor_nickname, content, source, captured_at
                FROM crm_events WHERE lead_id IS NOT NULL ORDER BY id
                """
            ).fetchall()
            unread_rows = conn.execute(
                "SELECT contact_nickname FROM inbox_dms WHERE unread = 1"
            ).fetchall()

        note_titles = {row["id"]: (row["title"] or row["author_nickname"] or "") for row in notes_rows}
        comment_texts = {row["id"]: (row["comment_text"] or "") for row in comments_rows}
        unread_nicknames = {row["contact_nickname"] for row in unread_rows}

        events_by_lead: dict[int, list[dict[str, str]]] = {}
        for row in events_rows:
            events_by_lead.setdefault(int(row["lead_id"]), []).append(
                {
                    "event_type": row["event_type"],
                    "actor_nickname": row["actor_nickname"] or "",
                    "content": row["content"] or "",
                    "source": row["source"] or "",
                    "captured_at": row["captured_at"] or "",
                }
            )

        board: list[dict[str, Any]] = []
        for lead in leads:
            board.append(
                {
                    "id": int(lead["id"]),
                    "nickname": lead["nickname"] or "",
                    "xhs_id": lead["xhs_id"] or "",
                    "bio": lead["bio"] or "",
                    "followers_count": lead["followers_count"] or "",
                    "lead_tag": lead["lead_tag"] or "",
                    "stage": lead["stage"] or "新线索",
                    "owner_account": lead["owner_account"] or "",
                    "notes": lead["notes"] or "",
                    "source_keyword": lead["source_keyword"] or "",
                    "source_note": note_titles.get(lead["source_note_id"], "") if lead["source_note_id"] else "",
                    "source_comment": comment_texts.get(lead["source_comment_id"], "") if lead["source_comment_id"] else "",
                    "screenshot_path": lead["screenshot_path"] or "",
                    "captured_at": lead["captured_at"] or "",
                    "has_unread_dm": bool(lead["nickname"] in unread_nicknames),
                    "events": events_by_lead.get(int(lead["id"]), []),
                }
            )
        return board

    def board_stats(self) -> dict[str, Any]:
        with self._connection() as conn:
            stage_counts = {
                row["stage"] or "新线索": row["n"]
                for row in conn.execute("SELECT stage, COUNT(*) AS n FROM recon_leads GROUP BY stage")
            }
            totals = {
                "notes": conn.execute("SELECT COUNT(*) FROM recon_notes").fetchone()[0],
                "comments": conn.execute("SELECT COUNT(*) FROM recon_comments").fetchone()[0],
                "leads": conn.execute("SELECT COUNT(*) FROM recon_leads").fetchone()[0],
                "competitors": conn.execute(
                    "SELECT COUNT(*) FROM recon_leads WHERE lead_tag = 'competitor'"
                ).fetchone()[0],
                "unread_inquiries": conn.execute(
                    "SELECT COUNT(*) FROM inbox_dms WHERE unread = 1"
                ).fetchone()[0],
            }
        return {"stages": stage_counts, "totals": totals}