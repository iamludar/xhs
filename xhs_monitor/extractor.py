from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .models import ProfileSnapshot, SelfMetricsSnapshot


COUNT_LABELS = {
    "following_count": ("关注", "following"),
    "followers_count": ("粉丝", "followers"),
    "likes_collects_count": ("获赞", "收藏", "赞和收藏", "likes"),
}
SELF_METRIC_LABELS = {
    "following_count": ("关注", "鍏虫敞", "following"),
    "followers_count": ("粉丝", "绮変笣", "followers"),
    "comments_count": ("评论", "璇勮", "comments"),
    "favorites_count": ("收藏", "鏀惰棌", "favorites", "collects"),
}


def parse_profile_source(account_input: str, page_source: str) -> ProfileSnapshot:
    texts = extract_visible_texts(page_source)
    snapshot = ProfileSnapshot(account_input=account_input, raw_texts=texts)

    snapshot.profile_url = extract_profile_url(texts)
    snapshot.xhs_id = extract_xhs_id(texts)
    snapshot.nickname = extract_nickname(texts)
    snapshot.bio = extract_bio(texts, snapshot.nickname)

    for field_name, labels in COUNT_LABELS.items():
        setattr(snapshot, field_name, extract_count(texts, labels))

    snapshot.recent_notes = extract_recent_notes(texts, exclude={snapshot.nickname, snapshot.bio, snapshot.xhs_id})
    return snapshot


def parse_self_metrics_source(page_source: str, account_input: str = "self") -> SelfMetricsSnapshot:
    texts = extract_visible_texts(page_source)
    snapshot = SelfMetricsSnapshot(account_input=account_input, raw_texts=texts)

    for field_name, labels in SELF_METRIC_LABELS.items():
        setattr(snapshot, field_name, extract_count(texts, labels))

    return snapshot


def extract_visible_texts(page_source: str) -> list[str]:
    try:
        root = ET.fromstring(page_source.encode("utf-8"))
    except ET.ParseError:
        return []

    texts: list[str] = []
    seen: set[str] = set()
    for element in root.iter():
        for attr in ("text", "content-desc"):
            value = (element.attrib.get(attr) or "").strip()
            value = normalize_text(value)
            if value and value not in seen:
                seen.add(value)
                texts.append(value)
    return texts


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def extract_profile_url(texts: list[str]) -> str:
    for text in texts:
        match = re.search(r"https?://(?:www\.)?xiaohongshu\.com/[^\s]+", text, re.I)
        if match:
            return match.group(0)
    return ""


def extract_xhs_id(texts: list[str]) -> str:
    patterns = [
        r"小红书号[:：\s]*([A-Za-z0-9_.-]+)",
        r"XHS ID[:：\s]*([A-Za-z0-9_.-]+)",
        r"ID[:：\s]*([A-Za-z0-9_.-]+)",
    ]
    for text in texts:
        for pattern in patterns:
            match = re.search(pattern, text, re.I)
            if match:
                return match.group(1)
    return ""


def extract_nickname(texts: list[str]) -> str:
    blocked = {
        "关注",
        "粉丝",
        "获赞与收藏",
        "获赞和收藏",
        "笔记",
        "收藏",
        "赞过",
        "搜索",
        "分享",
        "返回",
    }
    for text in texts[:20]:
        if text.startswith("头像,"):
            return text.split(",", 1)[1].strip()
        if text in blocked:
            continue
        if "小红书号" in text or text.startswith("ID"):
            continue
        if len(text) <= 24 and not re.fullmatch(r"[\d.,万wWkK]+", text):
            return text
    return ""


def extract_bio(texts: list[str], nickname: str) -> str:
    for text in texts[:40]:
        if text == nickname:
            continue
        if text.startswith("头像,"):
            continue
        if any(token in text for token in ("小红书号", "关注", "粉丝", "获赞", "笔记", "收藏")):
            continue
        if text.startswith("IP：") or text.startswith("IP:"):
            continue
        if 4 <= len(text) <= 120:
            return text
    return ""


def extract_count(texts: list[str], labels: tuple[str, ...]) -> str:
    for index, text in enumerate(texts):
        for label in labels:
            value = count_from_text(text, label)
            if value:
                return value
        if any(label in text for label in labels):
            nearby = texts[max(0, index - 2) : min(len(texts), index + 3)]
            for candidate in nearby:
                if candidate != text and looks_like_count(candidate):
                    return candidate
    return ""


def count_from_text(text: str, label: str) -> str:
    patterns = [
        rf"([\d,.]+(?:万|w|W|k|K)?)\s*{re.escape(label)}",
        rf"{re.escape(label)}\s*([\d,.]+(?:万|w|W|k|K)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return ""


def looks_like_count(text: str) -> bool:
    return bool(re.fullmatch(r"[\d,.]+(?:万|w|W|k|K)?", text))


def extract_recent_notes(texts: list[str], exclude: set[str] | None = None) -> list[dict[str, str]]:
    notes: list[dict[str, str]] = []
    blocked_fragments = ("关注", "粉丝", "小红书号", "获赞")
    blocked_exact = {"搜索", "返回", "分享", "更多", "私信"}
    exclude = {item for item in (exclude or set()) if item}

    for text in texts:
        if len(notes) >= 10:
            break
        if text in exclude:
            continue
        if text.startswith("头像,"):
            continue
        if "容器" in text:
            continue
        if text in blocked_exact:
            continue
        if any(fragment in text for fragment in blocked_fragments):
            continue
        if len(text) < 6 or len(text) > 80:
            continue
        if re.fullmatch(r"[\d,.]+(?:万|w|W|k|K)?", text):
            continue
        if text.startswith("#"):
            continue
        notes.append({"title": text})
    return notes
