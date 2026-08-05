from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class ProfileSnapshot:
    account_input: str
    captured_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    profile_url: str = ""
    xhs_id: str = ""
    nickname: str = ""
    bio: str = ""
    following_count: str = ""
    followers_count: str = ""
    likes_collects_count: str = ""
    recent_notes: list[dict[str, str]] = field(default_factory=list)
    raw_texts: list[str] = field(default_factory=list)

    def comparable_fields(self) -> dict[str, Any]:
        return {
            "profile_url": self.profile_url,
            "xhs_id": self.xhs_id,
            "nickname": self.nickname,
            "bio": self.bio,
            "following_count": self.following_count,
            "followers_count": self.followers_count,
            "likes_collects_count": self.likes_collects_count,
            "recent_notes": self.recent_notes,
        }


@dataclass
class SelfMetricsSnapshot:
    account_input: str = "self"
    captured_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    following_count: str = ""
    followers_count: str = ""
    comments_count: str = ""
    favorites_count: str = ""
    raw_texts: list[str] = field(default_factory=list)

    def comparable_fields(self) -> dict[str, Any]:
        return {
            "following_count": self.following_count,
            "followers_count": self.followers_count,
            "comments_count": self.comments_count,
            "favorites_count": self.favorites_count,
        }


@dataclass
class NoteComment:
    nickname: str
    text: str
    when_text: str = ""
    ip_location: str = ""
    likes: str = ""


@dataclass
class DmConversation:
    nickname: str
    preview: str = ""
    time_label: str = ""
    unread: bool = False


@dataclass
class ConversationMessage:
    sender: str
    text: str
    time_label: str = ""


@dataclass
class CommentNotification:
    actor: str
    relationship: str = ""
    action: str = ""
    date: str = ""
    snippet: str = ""