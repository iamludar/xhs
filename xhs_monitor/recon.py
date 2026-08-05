from __future__ import annotations

import argparse
import logging
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path

from selenium.webdriver.common.by import By

from .appium_client import strip_xml_declaration
from .config import load_config
from .extractor import (
    classify_comment,
    classify_profile,
    extract_note_meta,
    extract_visible_texts,
    parse_note_comments,
    parse_profile_source,
)
from .logging_utils import configure_logging
from .random_browse import RandomBrowseAssistant, bounded_minutes
from .storage import ReconStore

LOGGER = logging.getLogger(__name__)

DEFAULT_RECON_KEYWORDS = [
    "免联考硕士",
    "国际硕士",
    "一年制硕士",
    "水硕",
    "在职读研",
    "出国读研",
    "硕士申请",
]

PROFILE_MARKERS = ("小红书号", "IP：", "IP:")
PROFILE_SECONDARY_MARKERS = ("关注", "粉丝", "获赞")
NOTE_PAGE_MARKERS = ("评论框", "回复", "说点什么", "点赞", "收藏", "分享")
BLOCKED_COMMENTER_NICKNAMES = ("用户已注销", "已注销", "小红书用户")


@dataclass(frozen=True)
class ReconSettings:
    keywords: list[str]
    max_minutes: int
    max_notes_per_keyword: int = 5
    max_comments_per_note: int = 30
    max_profile_visits: int = 10

    @property
    def max_seconds(self) -> int:
        return self.max_minutes * 60


class ReconAssistant(RandomBrowseAssistant):
    """Read-only reconnaissance: search notes, harvest comments, visit promising profiles."""

    def run(self, driver: object, settings: ReconSettings, store: ReconStore) -> dict[str, int]:
        deadline = time.monotonic() + settings.max_seconds
        run_id = store.start_recon_run(settings.keywords, self.config.device_name)
        counters = {"notes": 0, "comments": 0, "leads": 0}
        visited_nicknames: set[str] = set()
        profile_budget = settings.max_profile_visits
        screenshot_dir = self.config.output_dir / "recon_profiles" / time.strftime("%Y%m%d_%H%M%S")

        self._open_app(driver)
        self.return_to_stable_page(driver)

        for keyword in settings.keywords:
            if time.monotonic() >= deadline:
                break
            LOGGER.info("Recon keyword=%s", keyword)
            try:
                self.search_keyword(driver, keyword)
            except RuntimeError as exc:
                LOGGER.warning("Search failed for keyword=%s: %s", keyword, exc)
                continue
            self.pause(2.0, 4.0, deadline)

            opened_here = 0
            idle_scrolls = 0
            clicked_keys: set[str] = set()
            while (
                opened_here < settings.max_notes_per_keyword
                and time.monotonic() < deadline
                and idle_scrolls < 3
            ):
                target = self._pick_note_candidate(driver, clicked_keys)
                if target is None:
                    self.scroll(driver, context="results")
                    self.pause(1.0, 2.0, deadline)
                    idle_scrolls += 1
                    continue
                element, key = target
                clicked_keys.add(key)
                idle_scrolls = 0
                try:
                    element.click()
                except Exception:
                    LOGGER.debug("Note candidate click failed.", exc_info=True)
                    continue
                time.sleep(self.config.page_load_wait_seconds)

                profile_budget = self.process_note(
                    driver=driver,
                    keyword=keyword,
                    run_id=run_id,
                    store=store,
                    settings=settings,
                    deadline=deadline,
                    visited_nicknames=visited_nicknames,
                    profile_budget=profile_budget,
                    counters=counters,
                    screenshot_dir=screenshot_dir,
                )
                opened_here += 1
                self.return_to_results(driver)
                self.pause(1.5, 3.0, deadline)

        store.finish_recon_run(run_id, counters["notes"], counters["comments"], counters["leads"])
        LOGGER.info(
            "Recon run finished. notes=%s comments=%s leads=%s",
            counters["notes"],
            counters["comments"],
            counters["leads"],
        )
        return counters

    def _pick_note_candidate(self, driver: object, clicked_keys: set[str]):
        for element in self.note_candidates(driver):
            key = self._element_fingerprint(element)
            if not key or key in clicked_keys:
                continue
            return element, key
        return None

    def _element_fingerprint(self, element: object) -> str:
        try:
            text = " ".join(
                (element.get_attribute("text") or "", element.get_attribute("content-desc") or "")
            ).strip()
        except Exception:
            return ""
        if len(text) >= 8:
            return text
        try:
            rect = element.rect
            return f"{text}|{int(rect.get('y', 0))}"
        except Exception:
            return text

    def process_note(
        self,
        driver: object,
        keyword: str,
        run_id: int,
        store: ReconStore,
        settings: ReconSettings,
        deadline: float,
        visited_nicknames: set[str],
        profile_budget: int,
        counters: dict[str, int],
        screenshot_dir: Path,
    ) -> int:
        """Collect one note's meta + comments and visit promising commenters.

        Comments are harvested page by page while scrolling, and interesting
        commenters are visited immediately, while their nickname is still
        visible on screen. Returns the remaining profile budget.
        """
        self.pause(2.0, 5.0, deadline)
        sources = [self.get_page_source(driver)]
        meta = extract_note_meta(sources[0])

        note_id = store.add_recon_note(run_id, keyword, meta)
        if note_id is None:
            LOGGER.info(
                "Note already collected; skipping. author=%s",
                meta.get("author_nickname") or "-",
            )
            return profile_budget
        counters["notes"] += 1
        author_nickname = meta.get("author_nickname") or ""
        seen_comments: set[tuple[str, str]] = set()

        new_count, profile_budget = self._process_page_comments(
            driver=driver,
            source=sources[0],
            keyword=keyword,
            note_id=note_id,
            author_nickname=author_nickname,
            store=store,
            settings=settings,
            deadline=deadline,
            visited_nicknames=visited_nicknames,
            profile_budget=profile_budget,
            counters=counters,
            screenshot_dir=screenshot_dir,
            seen_comments=seen_comments,
        )

        empty_pages = 0
        saw_comments = new_count > 0
        for _ in range(8):
            if time.monotonic() >= deadline:
                break
            self._scroll_down(driver)
            self.pause(1.2, 2.5, deadline)
            source = self.get_page_source(driver)
            sources.append(source)
            new_count, profile_budget = self._process_page_comments(
                driver=driver,
                source=source,
                keyword=keyword,
                note_id=note_id,
                author_nickname=author_nickname,
                store=store,
                settings=settings,
                deadline=deadline,
                visited_nicknames=visited_nicknames,
                profile_budget=profile_budget,
                counters=counters,
                screenshot_dir=screenshot_dir,
                seen_comments=seen_comments,
            )
            if new_count > 0:
                saw_comments = True
                empty_pages = 0
            elif saw_comments:
                empty_pages += 1
                if empty_pages >= 2:
                    break

        LOGGER.info(
            "Note collected. author=%s likes=%s comments_parsed=%s",
            author_nickname or "-",
            meta.get("likes_count") or "-",
            len(seen_comments),
        )
        return profile_budget

    def _process_page_comments(
        self,
        driver: object,
        source: str,
        keyword: str,
        note_id: int,
        author_nickname: str,
        store: ReconStore,
        settings: ReconSettings,
        deadline: float,
        visited_nicknames: set[str],
        profile_budget: int,
        counters: dict[str, int],
        screenshot_dir: Path,
        seen_comments: set[tuple[str, str]],
    ) -> tuple[int, int]:
        """Store unseen comments from one page and visit interesting ones inline."""
        comments = parse_note_comments(source)[: settings.max_comments_per_note]
        new_count = 0
        for comment in comments:
            key = (comment.nickname, comment.text)
            if key in seen_comments:
                continue
            seen_comments.add(key)
            new_count += 1
            tag = tag_comment(comment.text, comment.nickname, author_nickname)
            comment_id = store.add_recon_comment(note_id, comment, tag)
            counters["comments"] += 1
            if not tag or comment.nickname in visited_nicknames:
                continue
            if comment.nickname in BLOCKED_COMMENTER_NICKNAMES:
                continue
            if profile_budget <= 0 or time.monotonic() >= deadline:
                continue
            visited_nicknames.add(comment.nickname)
            if self.visit_commenter_profile(
                driver=driver,
                nickname=comment.nickname,
                keyword=keyword,
                note_id=note_id,
                comment_id=comment_id,
                tag=tag,
                store=store,
                counters=counters,
                deadline=deadline,
                screenshot_dir=screenshot_dir,
            ):
                profile_budget -= 1
        return new_count, profile_budget

    def visit_commenter_profile(
        self,
        driver: object,
        nickname: str,
        keyword: str,
        note_id: int,
        comment_id: int,
        tag: str,
        store: ReconStore,
        counters: dict[str, int],
        deadline: float,
        screenshot_dir: Path,
    ) -> bool:
        element = self._find_first(
            driver,
            [(By.XPATH, f"//*[@clickable='true' and @text={self._xpath_literal(nickname)}]")],
        )
        if element is None:
            LOGGER.info("Commenter not visible on current page: %s", nickname)
            return False
        try:
            element.click()
        except Exception:
            LOGGER.debug("Profile click failed for %s.", nickname, exc_info=True)
            return False
        time.sleep(self.config.page_load_wait_seconds + 1)

        source = self.get_page_source(driver)
        if not self._looks_like_profile(source):
            LOGGER.warning("Did not land on a profile page for %s; going back.", nickname)
            self._press_back(driver)
            return False

        page_source = self.collect_scrolled_source(driver)
        snapshot = parse_profile_source(nickname, page_source)
        if not snapshot.nickname:
            snapshot = replace(snapshot, nickname=nickname)

        lead_tag = "competitor" if tag == "competitor" else "customer"
        if classify_profile(snapshot.bio, snapshot.recent_notes) == "competitor":
            lead_tag = "competitor"

        screenshot_path = self._save_screenshot(driver, screenshot_dir, nickname)
        created = store.save_recon_lead(
            snapshot,
            lead_tag=lead_tag,
            source_keyword=keyword,
            source_note_id=note_id,
            source_comment_id=comment_id,
            screenshot_path=screenshot_path,
        )
        if created:
            counters["leads"] += 1
        LOGGER.info(
            "Profile visited. nickname=%s tag=%s xhs_id=%s followers=%s new=%s",
            nickname,
            lead_tag,
            snapshot.xhs_id or "-",
            snapshot.followers_count or "-",
            created,
        )
        self._press_back(driver)
        time.sleep(1.5)
        return True

    def _looks_like_profile(self, source: str) -> bool:
        texts = extract_visible_texts(source)
        if any(marker in text for text in texts for marker in PROFILE_MARKERS):
            return True
        secondary = sum(1 for marker in PROFILE_SECONDARY_MARKERS if any(marker in text for text in texts))
        return secondary >= 3

    def _on_note_page(self, driver: object) -> bool:
        try:
            source = self.get_page_source(driver)
        except Exception:
            return False
        texts = extract_visible_texts(source)
        return any(marker in text for text in texts for marker in NOTE_PAGE_MARKERS)

    def _press_back(self, driver: object) -> None:
        try:
            driver.press_keycode(4)
            time.sleep(1)
        except Exception:
            LOGGER.debug("press_keycode BACK failed.", exc_info=True)

    def _save_screenshot(self, driver: object, screenshot_dir: Path, nickname: str) -> str:
        try:
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            safe_name = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", nickname)[:24] or "profile"
            path = screenshot_dir / f"{safe_name}_{int(time.time())}.png"
            if driver.get_screenshot_as_file(str(path)):
                return str(path)
        except Exception:
            LOGGER.debug("Screenshot failed for %s.", nickname, exc_info=True)
        return ""

    @staticmethod
    def _xpath_literal(value: str) -> str:
        if "'" not in value:
            return f"'{value}'"
        if '"' not in value:
            return f'"{value}"'
        return "concat('" + "',\"'\",'".join(value.split("'")) + ")"


def tag_comment(comment_text: str, nickname: str, author_nickname: str) -> str:
    """The note author replying in their own comment section is a peer by definition."""
    if author_nickname and nickname == author_nickname:
        return "competitor"
    return classify_comment(comment_text, nickname)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Recon Xiaohongshu note comments for prospective customers and peers (read-only)."
    )
    parser.add_argument("--config", default="config.yaml", help="Path to config yaml.")
    parser.add_argument("--keywords", help="Comma-separated keywords; at most 3 are used.")
    parser.add_argument("--max-minutes", type=int, default=30, help="Maximum runtime. Hard-capped at 30 minutes.")
    parser.add_argument("--max-notes-per-keyword", type=int, default=5, help="Notes to open per keyword (max 10).")
    parser.add_argument("--max-comments-per-note", type=int, default=30, help="Comments to record per note (max 60).")
    parser.add_argument("--max-profile-visits", type=int, default=10, help="Total profile visits per run (max 20).")
    return parser


def build_settings(args: argparse.Namespace) -> ReconSettings:
    if args.keywords:
        keywords = [item.strip() for item in args.keywords.replace("，", ",").split(",") if item.strip()]
    else:
        keywords = list(DEFAULT_RECON_KEYWORDS)
    keywords = keywords[:3] or list(DEFAULT_RECON_KEYWORDS[:3])
    return ReconSettings(
        keywords=keywords,
        max_minutes=bounded_minutes(int(args.max_minutes)),
        max_notes_per_keyword=max(1, min(int(args.max_notes_per_keyword), 10)),
        max_comments_per_note=max(1, min(int(args.max_comments_per_note), 60)),
        max_profile_visits=max(0, min(int(args.max_profile_visits), 20)),
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = build_settings(args)
    config = load_config(args.config)
    configure_logging(config.output_dir)

    store = ReconStore(config.output_dir)
    assistant = ReconAssistant(config)
    with assistant.session() as driver:
        counters = assistant.run(driver, settings, store)

    store.export_recon_leads_csv()
    LOGGER.info("Leads CSV exported to %s", store.leads_csv_path)
    return 0 if counters.get("comments") else 1