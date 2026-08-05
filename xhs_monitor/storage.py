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
