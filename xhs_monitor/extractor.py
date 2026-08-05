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


COMMENT_TIME_LABEL_RE = re.compile(
    r"^(?P<when>(?:\d+\s*(?:分钟|小时|天|周|个月)前)|(?:昨天(?:\s+\d{1,2}:\d{2})?)|(?:今天(?:\s+\d{1,2}:\d{2})?)|刚刚|(?:\d{4}-\d{1,2}-\d{1,2})|(?:\d{1,2}-\d{1,2}))(?:\s+(?P<ip>[^\s回复]{1,12}))?\s*回复$"
)
COUNT_TEXT_RE = re.compile(r"^[\d,.]+(?:万|w|W|k|K)?$")

COMMENT_BLOCK_NOISE = ("展开", "收起", "作者赞过", "热评", "精选评论", "已编辑", "回复", "翻译")


def _parent_map(root):
    return {child: parent for parent in root.iter() for child in parent}


def _climb(node, parent_map, levels):
    current = node
    for _ in range(levels):
        if current not in parent_map:
            break
        current = parent_map[current]
    return current


def _text_of(element) -> str:
    return normalize_text(element.attrib.get("text") or "")


def _is_nickname_candidate(element, text: str) -> bool:
    if element.attrib.get("clickable") != "true":
        return False
    if not text or len(text) > 30:
        return False
    if COMMENT_TIME_LABEL_RE.match(text):
        return False
    if COUNT_TEXT_RE.match(text):
        return False
    if text.startswith("#") or text.startswith("@"):
        return False
    if any(noise in text for noise in COMMENT_BLOCK_NOISE):
        return False
    return True


def parse_note_comments(page_source: str) -> list["NoteComment"]:
    """Extract comment blocks (nickname, text, time/ip line, likes) from a note detail page.

    Structure per comment block: clickable nickname TextView, clickable content TextView,
    then a time line like '5天前 山东 回复'. Comment blocks are delimited by those time lines.
    """
    from .models import NoteComment

    try:
        root = ET.fromstring(page_source.encode("utf-8"))
    except ET.ParseError:
        return []

    parent_map = _parent_map(root)
    comments: list[NoteComment] = []
    seen: set[tuple[str, str]] = set()

    for element in root.iter():
        text = _text_of(element)
        match = COMMENT_TIME_LABEL_RE.match(text)
        if not match:
            continue

        time_node = element
        container = time_node
        for _ in range(6):
            if container not in parent_map:
                break
            container = parent_map[container]
            ordered: list[tuple[object, str]] = []
            for node in container.iter():
                node_text = _text_of(node)
                if node_text:
                    ordered.append((node, node_text))

            time_index = -1
            for index, (node, _node_text) in enumerate(ordered):
                if node is time_node:
                    time_index = index
                    break
            if time_index < 1:
                continue

            # Boundary: the previous time-line in this container starts the previous comment.
            boundary = -1
            for index in range(time_index - 1, -1, -1):
                if COMMENT_TIME_LABEL_RE.match(ordered[index][1]):
                    boundary = index
                    break

            nickname = ""
            nickname_index = -1
            for index in range(boundary + 1, time_index):
                node, node_text = ordered[index]
                if _is_nickname_candidate(node, node_text):
                    nickname = node_text
                    nickname_index = index
                    break
            if not nickname:
                continue

            body_parts = [
                node_text
                for _node, node_text in ordered[nickname_index + 1 : time_index]
                if not COMMENT_TIME_LABEL_RE.match(node_text) and node_text != nickname
            ]
            body = " ".join(body_parts).strip()

            likes = ""
            for _node, node_text in ordered[time_index + 1 :]:
                if COUNT_TEXT_RE.match(node_text):
                    likes = node_text
                    break

            key = (nickname, body)
            if key in seen:
                continue
            seen.add(key)
            comments.append(
                NoteComment(
                    nickname=nickname,
                    text=body,
                    when_text=match.group("when"),
                    ip_location=match.group("ip") or "",
                    likes=likes,
                )
            )
            break

    return comments


NOTE_META_DESC_PATTERNS = {
    "likes_count": re.compile(r"^(?:点赞|赞)\s*([\d,.]+(?:万|w|W|k|K)?)"),
    "comments_count": re.compile(r"^评论\s*([\d,.]+(?:万|w|W|k|K)?)"),
    "collects_count": re.compile(r"^收藏\s*([\d,.]+(?:万|w|W|k|K)?)"),
}

NOTE_META_BLOCKED = (
    "关注", "粉丝", "获赞", "搜索", "返回", "分享", "评论框", "说点什么",
    "综合", "最新", "筛选", "全部", "用户", "商品", "图片", "地点", "群聊",
    "猜你想搜", "展开", "收起", "回复", "点赞", "收藏", "评论",
)


def extract_note_meta(page_source: str) -> dict[str, str]:
    """Extract author nickname, engagement counts and a title guess from a note detail page."""
    try:
        root = ET.fromstring(page_source.encode("utf-8"))
    except ET.ParseError:
        return {"author_nickname": "", "likes_count": "", "comments_count": "", "collects_count": "", "title_guess": ""}

    meta = {"author_nickname": "", "likes_count": "", "comments_count": "", "collects_count": "", "title_guess": ""}

    ordered: list[tuple[object, str, str]] = []
    for element in root.iter():
        text = _text_of(element)
        desc = normalize_text(element.attrib.get("content-desc") or "")
        if text or desc:
            ordered.append((element, text, desc))

    for _element, text, desc in ordered:
        for field, pattern in NOTE_META_DESC_PATTERNS.items():
            if not meta[field]:
                match = pattern.match(desc) or pattern.match(text)
                if match:
                    meta[field] = match.group(1)

    for index, (_element, text, _desc) in enumerate(ordered):
        if text == "关注":
            for back in range(index - 1, max(-1, index - 6), -1):
                candidate = ordered[back][1]
                if candidate and candidate not in NOTE_META_BLOCKED and len(candidate) <= 30:
                    meta["author_nickname"] = candidate
                    break
            break

    suggestion_skip = 0
    for _element, text, _desc in ordered:
        if text == "猜你想搜":
            suggestion_skip = 3
            continue
        if suggestion_skip > 0:
            suggestion_skip -= 1
            continue
        if len(text) < 8 or len(text) > 120:
            continue
        if text.startswith("#") or text.startswith("@"):
            continue
        if text == meta["author_nickname"]:
            continue
        if any(blocked in text for blocked in NOTE_META_BLOCKED):
            continue
        if COMMENT_TIME_LABEL_RE.match(text) or COUNT_TEXT_RE.match(text):
            continue
        meta["title_guess"] = text
        break

    return meta


CUSTOMER_INTENT_KEYWORDS = (
    "怎么申请", "如何申请", "怎么报", "申请条件", "报名条件", "申请要求", "报考条件",
    "费用", "多少钱", "学费", "价格", "预算", "靠谱吗", "可靠吗", "真的吗", "是真是假",
    "求推荐", "推荐一下", "有推荐", "怎么联系", "联系方式", "已私", "私你", "私信", "咨询",
    "大专", "双非", "在职", "含金量", "留服", "中留服", "认证", "免联考", "免雅思",
    "好毕业", "毕业难", "能过吗", "通过率", "还有名额", "来得及", "水不水", "水吗",
)

COMPETITOR_COMMENT_KEYWORDS = (
    "保录", "保录取", "机构", "中介", "顾问", "老师帮你", "免费咨询", "免费规划", "免费评估",
    "+v", "+V", "加v", "加V", "加微", "薇信", "微信", "vx", "VX", "私聊我", "戳我主页",
    "看我主页", "主页有", "我们机构", "我们家", "一对一", "背景提升", "戳你", "戳我", "陌生人消息", "查看消息", "私你了", "私信我", "看我置顶", "置顶笔记",
)

COMPETITOR_PROFILE_KEYWORDS = (
    "留学中介", "留学咨询", "保录", "保录取", "免费咨询", "免费评估", "申请指导", "升学规划",
    "学历提升", "教育咨询", "签约", "文书", "择校", "背景提升", "我们机构", "顾问", "线上教育", "硕博", "教育科技", "培训学校",
)


def classify_comment(comment_text: str, nickname: str = "") -> str:
    """Return 'competitor', 'customer' or '' for a comment."""
    combined = f"{nickname} {comment_text}"
    if any(keyword in combined for keyword in COMPETITOR_COMMENT_KEYWORDS):
        return "competitor"
    if any(keyword in comment_text for keyword in CUSTOMER_INTENT_KEYWORDS):
        return "customer"
    return ""


def classify_profile(bio: str, recent_notes: list[dict[str, str]] | None = None) -> str:
    """Return 'competitor' when the profile itself looks like a peer agency."""
    parts = [bio or ""]
    for note in recent_notes or []:
        parts.append(str(note.get("title") or ""))
    combined = " ".join(parts)
    if any(keyword in combined for keyword in COMPETITOR_PROFILE_KEYWORDS):
        return "competitor"
    return ""


CONVERSATION_DESC_RE = re.compile(r"，")
NOTICE_TIME_RE = re.compile(
    r"^(?:\d+\s*分钟前|\d+\s*小时前|\d+\s*天前|昨天(?:\s+(?:上午|下午)\s*\d{1,2}:\d{2})?|今天(?:\s+(?:上午|下午)?\s*\d{1,2}:\d{2})?|刚刚|(?:上午|下午)\s*\d{1,2}:\d{2}|\d{1,2}:\d{2}|\d{1,2}月\d{1,2}号|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}|星期[一二三四五六日])$"
)
COMMENT_NOTICE_ANCHORS = ("评论了你的笔记", "回复了你的评论", "回复了你", "@了你", "赞了你的评论", "赞了你的回复")
NOTICE_ACTION_WORDS = {"回复", "赞", "资讯", "已收起不可见的评论", "时间停止评论不可见", "查看更多"}
NOTICE_ITEM_ENDS = {"回复", "赞"}
NOTICE_RELATIONSHIPS = ("你的好友", "你的粉丝", "你关注的人")
MESSAGE_TIME_RE = re.compile(
    r"^(?:\d+\s*分钟前|\d+\s*小时前|\d+\s*天前|昨天\s*(?:上午|下午)?\s*\d{0,2}:?\d{0,2}|今天|刚刚|(?:上午|下午)\s*\d{1,2}:\d{2}|\d{1,2}:\d{2}|以下是更早消息)$"
)


def extract_ordered_texts(page_source: str) -> list[str]:
    """All text/content-desc values in document order, without deduplication."""
    try:
        root = ET.fromstring(page_source.encode("utf-8"))
    except ET.ParseError:
        return []
    texts: list[str] = []
    for element in root.iter():
        for attr in ("text", "content-desc"):
            value = normalize_text(element.attrib.get(attr) or "")
            if value:
                texts.append(value)
    return texts


def parse_dm_conversations(page_source: str) -> list["DmConversation"]:
    """Parse the message-tab conversation list from content-desc '昵称，，，预览，时间' patterns."""
    from .models import DmConversation

    try:
        root = ET.fromstring(page_source.encode("utf-8"))
    except ET.ParseError:
        return []

    conversations: list[DmConversation] = []
    seen: set[str] = set()
    for element in root.iter():
        desc = normalize_text(element.attrib.get("content-desc") or "")
        if desc.count("，") < 2:
            continue
        parts = [part.strip() for part in desc.split("，")]
        name = parts[0]
        if not name or len(name) > 40:
            continue
        rest = [part for part in parts[1:] if part]
        unread = "未读" in rest
        rest = [part for part in rest if part != "未读"]
        if not rest:
            continue
        time_label = rest[-1]
        preview_parts = rest[:-1]
        preview = max(preview_parts, key=len) if preview_parts else ""
        if name in seen:
            continue
        seen.add(name)
        conversations.append(
            DmConversation(nickname=name, preview=preview, time_label=time_label, unread=unread)
        )
    return conversations


def parse_conversation_messages(page_source: str) -> list["ConversationMessage"]:
    """Parse message blocks (text, sender, time) from an opened DM conversation page."""
    from .models import ConversationMessage

    texts = extract_ordered_texts(page_source)
    messages: list[ConversationMessage] = []
    for index, text in enumerate(texts):
        if not MESSAGE_TIME_RE.match(text):
            continue
        sender = texts[index - 1] if index >= 1 else ""
        body = texts[index - 2] if index >= 2 else ""
        if not sender or sender in NOTICE_ACTION_WORDS or MESSAGE_TIME_RE.match(sender):
            continue
        if not body or body == sender or MESSAGE_TIME_RE.match(body):
            continue
        if body in ("以下是更早消息",):
            continue
        messages.append(ConversationMessage(sender=sender, text=body, time_label=text))
    return messages


def parse_comment_notifications(page_source: str) -> list["CommentNotification"]:
    """Parse '收到的评论和@' notification items."""
    from .models import CommentNotification

    texts = extract_ordered_texts(page_source)
    notifications: list[CommentNotification] = []
    for index, text in enumerate(texts):
        if text not in COMMENT_NOTICE_ANCHORS:
            continue
        relationship = ""
        prev = texts[index - 1] if index >= 1 else ""
        if prev in NOTICE_RELATIONSHIPS:
            relationship = prev
            actor = texts[index - 2] if index >= 2 else ""
        else:
            actor = prev
        if not actor or actor in NOTICE_ACTION_WORDS or NOTICE_TIME_RE.match(actor):
            continue
        date = ""
        snippet = ""
        for follow in texts[index + 1 : index + 8]:
            if follow in NOTICE_ITEM_ENDS or follow in COMMENT_NOTICE_ANCHORS:
                break
            if not date and NOTICE_TIME_RE.match(follow):
                date = follow
                continue
            if follow in NOTICE_ACTION_WORDS:
                continue
            if NOTICE_TIME_RE.match(follow):
                continue
            snippet = follow
            break
        notifications.append(
            CommentNotification(actor=actor, relationship=relationship, action=text, date=date, snippet=snippet)
        )
    return notifications