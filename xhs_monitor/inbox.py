from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass, field

from selenium.webdriver.common.by import By

from .appium_client import XhsAppiumMonitor
from .config import load_config
from .extractor import (
    extract_visible_texts,
    parse_comment_notifications,
    parse_conversation_messages,
    parse_dm_conversations,
)
from .logging_utils import configure_logging
from .models import CommentNotification, ConversationMessage, DmConversation
from .storage import CrmStore

LOGGER = logging.getLogger(__name__)

DEFAULT_INBOX_CONFIG = "config.A3QU9X3504W02849.yaml"
DEFAULT_INBOX_DATA_DIR = "data/mutual_20a22a590707"


@dataclass
class InboxSnapshot:
    conversations: list[DmConversation] = field(default_factory=list)
    opened_conversations: dict[str, list[ConversationMessage]] = field(default_factory=dict)
    notifications: list[CommentNotification] = field(default_factory=list)


class InboxAssistant(XhsAppiumMonitor):
    """Read-only scraper for the enterprise account inbox: DM list + comment notifications."""

    def run(
        self,
        driver: object,
        known_nicknames: set[str],
        max_conversation_opens: int = 3,
        max_seconds: int = 180,
    ) -> InboxSnapshot:
        deadline = time.monotonic() + max_seconds
        snapshot = InboxSnapshot()

        self._open_app(driver)
        time.sleep(2)
        self._settle_to_main_page(driver)
        if not self._open_messages_tab(driver):
            LOGGER.warning("Could not open the messages tab. Page texts: %s",
                           extract_visible_texts(self.get_page_source(driver))[:20])
            return snapshot
        time.sleep(self.config.page_load_wait_seconds + 1)

        source = self.get_page_source(driver)
        snapshot.conversations = parse_dm_conversations(source)
        LOGGER.info("Parsed %s DM conversations.", len(snapshot.conversations))

        to_open = [
            conversation
            for conversation in snapshot.conversations
            if (conversation.unread or conversation.nickname in known_nicknames)
            and conversation.nickname not in ("活动消息", "客服消息", "陌生人消息")
        ][:max_conversation_opens]
        for conversation in to_open:
            if time.monotonic() >= deadline:
                break
            messages = self._open_conversation(driver, conversation.nickname)
            if messages:
                snapshot.opened_conversations[conversation.nickname] = messages
                LOGGER.info(
                    "Conversation %s: %s messages, latest=%r",
                    conversation.nickname,
                    len(messages),
                    messages[0].text[:40] if messages else "",
                )
            self._press_back(driver)
            time.sleep(1.5)

        if time.monotonic() < deadline:
            notifications = self._open_comment_notifications(driver)
            snapshot.notifications = notifications
            LOGGER.info("Parsed %s comment notifications.", len(notifications))
            self._press_back(driver)

        return snapshot

    def _settle_to_main_page(self, driver: object) -> None:
        """Press back a few times to escape sub-pages/popups, then re-activate the app."""
        for _ in range(3):
            self._press_back(driver)
            time.sleep(0.5)
        self._open_app(driver)
        time.sleep(2)

    def _open_messages_tab(self, driver: object) -> bool:
        for by, value in (
            (By.XPATH, "//*[@clickable='true' and @content-desc='消息，未读']"),
            (By.XPATH, "//*[@clickable='true' and @content-desc='消息']"),
            (By.XPATH, "//*[@clickable='true' and @text='消息']"),
        ):
            try:
                element = driver.find_element(by, value)
                if element:
                    element.click()
                    return True
            except Exception:
                continue
        return False

    def _open_conversation(self, driver: object, nickname: str) -> list[ConversationMessage]:
        element = self._find_first(
            driver,
            [(By.XPATH, f"//*[@clickable='true' and starts-with(@content-desc, {_xpath_literal(nickname)})]")],
        )
        if element is None:
            LOGGER.info("Conversation row not found for %s.", nickname)
            return []
        try:
            element.click()
        except Exception:
            LOGGER.debug("Conversation click failed for %s.", nickname, exc_info=True)
            return []
        time.sleep(self.config.page_load_wait_seconds + 1)
        source = self.get_page_source(driver)
        return parse_conversation_messages(source)

    def _open_comment_notifications(self, driver: object) -> list[CommentNotification]:
        element = self._find_first(
            driver,
            [
                (By.XPATH, "//*[contains(@text, '评论和@')]"),
                (By.XPATH, "//*[contains(@content-desc, '评论和@')]"),
            ],
        )
        if element is None:
            LOGGER.info("Comment notification entry not found.")
            return []
        try:
            element.click()
        except Exception:
            LOGGER.debug("Comment notification click failed.", exc_info=True)
            return []
        time.sleep(self.config.page_load_wait_seconds + 1)
        source = self.get_page_source(driver)
        return parse_comment_notifications(source)

    def _press_back(self, driver: object) -> None:
        try:
            driver.press_keycode(4)
            time.sleep(1)
        except Exception:
            LOGGER.debug("press_keycode BACK failed.", exc_info=True)


def _xpath_literal(value: str) -> str:
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    return "concat('" + "',\"'\",'".join(value.split("'")) + ")"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scrape the XHS inbox (DM list + comment notifications), read-only.")
    parser.add_argument("--config", default=DEFAULT_INBOX_CONFIG, help="Path to device config yaml.")
    parser.add_argument("--data-dir", default=DEFAULT_INBOX_DATA_DIR, help="Directory holding xhs_monitor.sqlite3.")
    parser.add_argument("--max-conversation-opens", type=int, default=3, help="Conversations to open per run.")
    parser.add_argument("--max-seconds", type=int, default=180, help="Hard time cap for one run.")
    return parser


def main(argv: list[str] | None = None) -> int:
    from pathlib import Path

    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    configure_logging(Path(args.data_dir))

    store = CrmStore(Path(args.data_dir))
    known_nicknames = {lead["nickname"] for lead in store.leads_board() if lead["nickname"]}

    assistant = InboxAssistant(config)
    with assistant.session() as driver:
        snapshot = assistant.run(
            driver,
            known_nicknames=known_nicknames,
            max_conversation_opens=max(0, min(args.max_conversation_opens, 5)),
            max_seconds=max(60, args.max_seconds),
        )

    stats = store.record_inbox(snapshot.conversations, snapshot.notifications)
    LOGGER.info(
        "Inbox recorded. dms=%s dm_events=%s notifications=%s notice_events=%s",
        stats["dms"],
        stats["dm_events"],
        stats["notifications"],
        stats["notice_events"],
    )
    return 0 if snapshot.conversations else 1