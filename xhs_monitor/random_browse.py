from __future__ import annotations

import argparse
import logging
import random
import subprocess
import time
from dataclasses import dataclass
from urllib.parse import quote

from selenium.webdriver.common.by import By

from .appium_client import XhsAppiumMonitor, resolve_adb
from .config import MonitorConfig, load_config
from .extractor import extract_visible_texts
from .logging_utils import configure_logging

LOGGER = logging.getLogger(__name__)

PERSONA_KEYWORDS = {
    "穿搭": ["穿搭", "日常穿搭", "通勤穿搭", "显高穿搭"],
    "美妆": ["美妆", "底妆", "护肤", "口红试色"],
    "健身": ["健身", "减脂餐", "力量训练", "居家运动"],
    "旅行": ["旅行攻略", "周末去哪儿", "城市漫步", "拍照机位"],
    "家居": ["家居布置", "收纳", "租房改造", "装修灵感"],
    "母婴": ["母婴", "育儿经验", "宝宝辅食", "亲子日常"],
}

BLOCKED_TEXT_FRAGMENTS = (
    "关注",
    "粉丝",
    "搜索",
    "消息",
    "我的",
    "发布",
    "首页",
    "商城",
    "购物车",
    "评论",
    "点赞",
    "收藏",
    "分享",
)


@dataclass(frozen=True)
class BrowseSettings:
    persona: str
    keywords: list[str]
    max_minutes: int
    min_note_seconds: int
    max_note_seconds: int
    max_notes: int

    @property
    def max_seconds(self) -> int:
        return self.max_minutes * 60


class RandomBrowseAssistant(XhsAppiumMonitor):
    def run(self, driver: object, settings: BrowseSettings) -> int:
        deadline = time.monotonic() + settings.max_seconds
        opened_count = 0

        self._open_app(driver)
        self.return_to_stable_page(driver)

        while time.monotonic() < deadline and opened_count < settings.max_notes:
            keyword = random.choice(settings.keywords)
            LOGGER.info("Browsing persona=%s keyword=%s", settings.persona, keyword)
            self.search_keyword(driver, keyword)
            self.pause(2.0, 4.5, deadline)

            search_scrolls = random.randint(0, 2)
            for _ in range(search_scrolls):
                if time.monotonic() >= deadline:
                    break
                self.scroll(driver, context="results")
                self.pause(1.0, 2.5, deadline)

            if time.monotonic() >= deadline:
                break

            if not self.open_random_note(driver):
                LOGGER.info("No readable note candidate found for keyword=%s", keyword)
                self.scroll(driver, context="results")
                continue

            opened_count += 1
            stay_seconds = random.randint(settings.min_note_seconds, settings.max_note_seconds)
            self.read_note(driver, stay_seconds, deadline)
            self.return_to_results(driver)
            self.pause(1.0, 3.0, deadline)

        LOGGER.info("Random browse finished. opened_notes=%s max_minutes=%s", opened_count, settings.max_minutes)
        return opened_count

    def search_keyword(self, driver: object, keyword: str) -> None:
        if self.open_search_deep_link(keyword):
            time.sleep(self.config.page_load_wait_seconds)
            return

        search_button = self._find_first(
            driver,
            [
                (By.XPATH, "//*[contains(@text, '搜索') or contains(@content-desc, '搜索')]"),
                (By.XPATH, "//*[contains(@text, '鎼滅储') or contains(@content-desc, '鎼滅储')]"),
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
                (By.XPATH, "//*[contains(@text, '鎼滅储') or contains(@content-desc, '鎼滅储')]"),
            ],
        )
        if input_box is None:
            raise RuntimeError("Could not find Xiaohongshu search input.")

        input_box.clear()
        input_box.send_keys(keyword)
        self._press_enter(driver)
        time.sleep(self.config.page_load_wait_seconds)

    def open_search_deep_link(self, keyword: str) -> bool:
        encoded = quote(keyword, safe="")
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
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15,
                )
            except (OSError, subprocess.SubprocessError):
                continue
            if result.returncode == 0:
                return True
        return False

    def open_random_note(self, driver: object) -> bool:
        candidates = self.note_candidates(driver)
        if not candidates:
            return False
        random.choice(candidates).click()
        time.sleep(self.config.page_load_wait_seconds)
        return True

    def note_candidates(self, driver: object) -> list[object]:
        try:
            elements = list(driver.find_elements(By.XPATH, "//*[@clickable='true' and @displayed='true']"))
        except Exception:
            return []

        size = driver.get_window_size()
        height = int(size["height"])
        width = int(size["width"])
        candidates: list[object] = []
        for element in elements:
            if not self.looks_like_note_card(element, width, height):
                continue
            candidates.append(element)
        return candidates[:12]

    def looks_like_note_card(self, element: object, width: int, height: int) -> bool:
        try:
            rect = element.rect
            text = " ".join(
                (element.get_attribute("text") or "", element.get_attribute("content-desc") or "")
            ).strip()
        except Exception:
            return False

        if any(fragment in text for fragment in BLOCKED_TEXT_FRAGMENTS):
            return False
        if rect.get("width", 0) < width * 0.22 or rect.get("height", 0) < height * 0.08:
            return False
        y = rect.get("y", 0)
        return height * 0.12 <= y <= height * 0.84

    def read_note(self, driver: object, stay_seconds: int, deadline: float) -> None:
        note_deadline = min(time.monotonic() + stay_seconds, deadline)
        while time.monotonic() < note_deadline:
            self.pause(3.0, 8.0, note_deadline)
            if time.monotonic() >= note_deadline:
                break
            if random.random() < 0.72:
                self.scroll(driver, context="note")

    def scroll(self, driver: object, context: str) -> None:
        try:
            size = driver.get_window_size()
            width = int(size["width"])
            height = int(size["height"])
            x = int(width * random.uniform(0.46, 0.54))
            start_y = int(height * random.uniform(0.70, 0.82))
            end_y = int(height * random.uniform(0.30, 0.44))
            duration_ms = random.randint(380, 720)
            driver.swipe(x, start_y, x, end_y, duration_ms)
        except Exception:
            LOGGER.debug("Could not scroll %s.", context, exc_info=True)

    def return_to_results(self, driver: object) -> None:
        for _ in range(2):
            try:
                driver.press_keycode(4)
                time.sleep(1)
            except Exception:
                break
            texts = extract_visible_texts(driver.page_source)
            result_markers = ("搜索", "综合", "最新", "鎼滅储", "缁煎悎")
            if any(any(token in text for token in result_markers) for text in texts):
                return

    def return_to_stable_page(self, driver: object) -> None:
        for _ in range(3):
            try:
                driver.press_keycode(4)
                time.sleep(0.5)
            except Exception:
                return

    def pause(self, min_seconds: float, max_seconds: float, deadline: float) -> None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(max(0, min(random.uniform(min_seconds, max_seconds), remaining)))


def bounded_minutes(value: int) -> int:
    return max(1, min(30, value))


def parse_keywords(persona: str, keywords: str | None) -> list[str]:
    if keywords:
        values = [item.strip() for item in keywords.replace("，", ",").split(",")]
        return [item for item in values if item]

    persona_value = persona.strip()
    if not persona_value:
        return ["小红书"]

    for key, values in PERSONA_KEYWORDS.items():
        if key in persona_value:
            return values
    return [persona_value]


def build_settings(args: argparse.Namespace) -> BrowseSettings:
    min_note_seconds = max(5, int(args.min_note_seconds))
    max_note_seconds = max(min_note_seconds, int(args.max_note_seconds))
    return BrowseSettings(
        persona=args.persona.strip() or "默认",
        keywords=parse_keywords(args.persona, args.keywords),
        max_minutes=bounded_minutes(int(args.max_minutes)),
        min_note_seconds=min_note_seconds,
        max_note_seconds=max_note_seconds,
        max_notes=max(1, int(args.max_notes)),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Browse Xiaohongshu notes for a persona without interactive actions.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml.")
    parser.add_argument("--persona", required=True, help="Persona or content direction, such as 健身博主.")
    parser.add_argument("--keywords", help="Comma-separated keywords. Defaults to persona-related keywords.")
    parser.add_argument("--max-minutes", type=int, default=30, help="Maximum runtime. Hard-capped at 30 minutes.")
    parser.add_argument("--max-notes", type=int, default=30, help="Maximum notes to open before time runs out.")
    parser.add_argument("--min-note-seconds", type=int, default=12, help="Minimum read time for each note.")
    parser.add_argument("--max-note-seconds", type=int, default=75, help="Maximum read time for each note.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = build_settings(args)
    config = load_config(args.config)
    configure_logging(config.output_dir)

    assistant = RandomBrowseAssistant(config)
    with assistant.session() as driver:
        opened_count = assistant.run(driver, settings)

    return 0 if opened_count else 1
