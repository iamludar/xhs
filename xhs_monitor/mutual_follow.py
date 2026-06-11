from __future__ import annotations

import argparse
import logging
import subprocess
import time
from dataclasses import dataclass, field

from selenium.webdriver.common.by import By

from .appium_client import XhsAppiumMonitor, resolve_adb
from .config import load_config
from .extractor import extract_visible_texts
from .logging_utils import configure_logging

LOGGER = logging.getLogger(__name__)


@dataclass
class MutualFollowPostResult:
    index: int
    opened_note: bool
    opened_comments: bool
    visible_comments: list[str]


@dataclass
class MutualFollowResult:
    keyword: str
    post_limit: int
    posts: list[MutualFollowPostResult] = field(default_factory=list)

    @property
    def opened_count(self) -> int:
        return sum(1 for post in self.posts if post.opened_note)

    @property
    def comments_opened_count(self) -> int:
        return sum(1 for post in self.posts if post.opened_comments)


class MutualFollowAssistant(XhsAppiumMonitor):
    def run(
        self,
        driver: object,
        keyword: str,
        comment_limit: int,
        post_limit: int,
    ) -> MutualFollowResult:
        self._open_app(driver)
        self.search_keyword(driver, keyword)
        result = MutualFollowResult(keyword=keyword, post_limit=post_limit)

        for index in range(1, post_limit + 1):
            opened_note = self.open_note_at_index(driver, index)
            opened_comments = False
            comments: list[str] = []

            if opened_note:
                opened_comments = self.open_comments(driver)
                if opened_comments:
                    comments = self.visible_comments(driver, comment_limit)
                self.return_to_results(driver)

            result.posts.append(
                MutualFollowPostResult(
                    index=index,
                    opened_note=opened_note,
                    opened_comments=opened_comments,
                    visible_comments=comments,
                )
            )

            if not opened_note:
                break

        return result

    def search_keyword(self, driver: object, keyword: str) -> None:
        self.return_to_stable_page(driver)
        if self.open_search_deep_link(keyword):
            time.sleep(self.config.page_load_wait_seconds)
            return

        search_button = self._find_first(
            driver,
            [
                (By.XPATH, "//*[contains(@text, '搜索') or contains(@content-desc, '搜索')]"),
                (By.ID, f"{self.config.app_package}:id/search"),
            ],
        )
        if search_button is None:
            raise RuntimeError("Could not find Xiaohongshu search entry.")

        search_button.click()
        time.sleep(1)

        input_box = self._find_first(
            driver,
            [
                (By.CLASS_NAME, "android.widget.EditText"),
                (By.XPATH, "//*[contains(@text, '搜索') or contains(@content-desc, '搜索')]"),
            ],
        )
        if input_box is None:
            raise RuntimeError("Could not find Xiaohongshu search input.")

        input_box.clear()
        input_box.send_keys(keyword)
        self._press_enter(driver)
        time.sleep(self.config.page_load_wait_seconds)

    def return_to_stable_page(self, driver: object) -> None:
        self._open_app(driver)
        for _ in range(3):
            try:
                driver.press_keycode(4)
                time.sleep(0.5)
            except Exception:
                break
        self._open_app(driver)

    def open_search_deep_link(self, keyword: str) -> bool:
        encoded = quote_for_url(keyword)
        candidates = [
            f"xhsdiscover://search/result?keyword={encoded}",
            f"xhsdiscover://search?keyword={encoded}",
        ]
        for url in candidates:
            command = [resolve_adb()]
            if self.config.device_name:
                command += ["-s", self.config.device_name]
            command += [
                "shell",
                "am",
                "start",
                "-a",
                "android.intent.action.VIEW",
                "-d",
                url,
                self.config.app_package,
            ]
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=15)
            except (OSError, subprocess.SubprocessError):
                continue
            if result.returncode == 0:
                return True
        return False

    def open_note_at_index(self, driver: object, index: int) -> bool:
        note = self.find_note_candidate(driver, index)
        if note is None:
            return False
        note.click()
        time.sleep(self.config.page_load_wait_seconds)
        return True

    def find_note_candidate(self, driver: object, index: int) -> object | None:
        locators = [
            (By.XPATH, "//*[contains(@content-desc, '笔记') and @clickable='true']"),
            (By.XPATH, "//*[contains(@text, '笔记') and @clickable='true']"),
            (By.XPATH, "//*[@clickable='true' and @displayed='true']"),
        ]
        candidates: list[object] = []
        for by, value in locators:
            try:
                candidates = list(driver.find_elements(by, value))
            except Exception:
                candidates = []
            if candidates:
                break

        target_position = ((index - 1) % 4) + 1
        if target_position > len(candidates):
            self.scroll_results(driver)
            try:
                candidates = list(driver.find_elements(locators[-1][0], locators[-1][1]))
            except Exception:
                candidates = []

        if not candidates:
            return None
        return candidates[min(target_position - 1, len(candidates) - 1)]

    def return_to_results(self, driver: object) -> None:
        for _ in range(2):
            try:
                driver.press_keycode(4)
                time.sleep(1)
            except Exception:
                break
            texts = extract_visible_texts(driver.page_source)
            if any("搜索" in text or "综合" in text or "最新" in text for text in texts):
                break
        self.scroll_results(driver)

    def scroll_results(self, driver: object) -> None:
        try:
            size = driver.get_window_size()
            width = int(size["width"])
            height = int(size["height"])
            driver.swipe(width // 2, int(height * 0.78), width // 2, int(height * 0.34), 450)
            time.sleep(1)
        except Exception:
            LOGGER.debug("Could not scroll search results.", exc_info=True)

    def open_comments(self, driver: object) -> bool:
        comment_button = self._find_first(
            driver,
            [
                (By.XPATH, "//*[contains(@content-desc, '评论') and @clickable='true']"),
                (By.XPATH, "//*[contains(@text, '评论') and @clickable='true']"),
                (By.XPATH, "//*[contains(@content-desc, '说点什么') or contains(@text, '说点什么')]"),
            ],
        )
        if comment_button is None:
            if not self.tap_comment_area(driver):
                LOGGER.info("Could not find comments button. Visible texts: %s", extract_visible_texts(driver.page_source)[:30])
                return False
            time.sleep(self.config.page_load_wait_seconds)
            return True
        comment_button.click()
        time.sleep(self.config.page_load_wait_seconds)
        return True

    def tap_comment_area(self, driver: object) -> bool:
        try:
            size = driver.get_window_size()
            width = int(size["width"])
            height = int(size["height"])
            # Xiaohongshu's comment action is commonly on the right side or near the bottom input bar.
            for x, y in (
                (int(width * 0.92), int(height * 0.62)),
                (int(width * 0.50), int(height * 0.92)),
                (int(width * 0.90), int(height * 0.78)),
            ):
                driver.tap([(x, y)], 150)
                time.sleep(1)
                texts = extract_visible_texts(driver.page_source)
                if any("评论" in text or "说点什么" in text for text in texts):
                    return True
        except Exception:
            LOGGER.debug("Coordinate fallback for comments failed.", exc_info=True)
        return False

    def visible_comments(self, driver: object, limit: int) -> list[str]:
        texts = extract_visible_texts(driver.page_source)
        return filter_comment_texts(texts, limit)

def filter_comment_texts(texts: list[str], limit: int) -> list[str]:
    blocked_exact = {"评论", "发送", "回复", "赞", "收藏", "分享", "关注", "说点什么..."}
    blocked_fragments = ("条评论", "全部评论", "展开", "收起", "键盘", "表情")
    comments: list[str] = []

    for text in texts:
        value = text.strip()
        if not value or value in blocked_exact:
            continue
        if any(fragment in value for fragment in blocked_fragments):
            continue
        if len(value) < 2 or len(value) > 160:
            continue
        if value not in comments:
            comments.append(value)
        if len(comments) >= limit:
            break

    return comments


def quote_for_url(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Open Xiaohongshu mutual-follow content and inspect visible comments.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml.")
    parser.add_argument("--keyword", default="互粉", help="Search keyword.")
    parser.add_argument("--post-limit", type=int, default=10, help="Maximum posts to open.")
    parser.add_argument("--comment-limit", type=int, default=8, help="Maximum visible comment-like texts to print.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    configure_logging(config.output_dir)

    assistant = MutualFollowAssistant(config)
    with assistant.session() as driver:
        result = assistant.run(
            driver=driver,
            keyword=args.keyword,
            comment_limit=max(1, args.comment_limit),
            post_limit=max(1, args.post_limit),
        )

    LOGGER.info("Keyword: %s", result.keyword)
    LOGGER.info("Post limit: %s", result.post_limit)
    LOGGER.info("Opened posts: %s", result.opened_count)
    LOGGER.info("Opened comment areas: %s", result.comments_opened_count)
    for post in result.posts:
        LOGGER.info("Post %s opened=%s comments_opened=%s", post.index, post.opened_note, post.opened_comments)
        for index, comment in enumerate(post.visible_comments, start=1):
            LOGGER.info("Post %s visible comment %s: %s", post.index, index, comment)

    return 0 if result.opened_count else 1
