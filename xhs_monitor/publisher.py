from __future__ import annotations

import argparse
import hashlib
import json
import logging
import mimetypes
import re
import subprocess
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from selenium.webdriver.common.by import By

from .appium_client import AppiumUnavailableError, XhsAppiumMonitor
from .config import config_to_capabilities, load_config
from .gallery import DEFAULT_ALBUM_DIR, push_image_to_gallery, resolve_adb
from .logging_utils import configure_logging

LOGGER = logging.getLogger(__name__)
CONFIRM_TOKEN_PREFIX = "publish"


@dataclass(frozen=True)
class NoteDraft:
    images: list[Path]
    title: str
    body: str
    tags: list[str] = field(default_factory=list)

    @property
    def composed_body(self) -> str:
        tag_line = format_tags(self.tags)
        if not tag_line:
            return self.body.strip()
        body = self.body.strip()
        return f"{body}\n\n{tag_line}" if body else tag_line


class PublishDraftAssistant(XhsAppiumMonitor):
    def prepare_draft(
        self,
        driver: object,
        draft: NoteDraft,
        skip_push: bool = False,
        publish: bool = False,
    ) -> None:
        remote_paths: list[str] = []
        if not skip_push:
            remote_paths = self.push_images(draft.images)

        if remote_paths:
            self.open_shared_image(remote_paths[0])
            if len(remote_paths) > 1:
                LOGGER.warning("Shared the first image automatically. Add remaining images manually from the editor.")
        else:
            self._open_app(driver)
            self.open_publish_entry(driver)
            self.allow_common_prompts(driver)
            self.select_images(driver, len(draft.images))
            self.tap_next(driver)

        self.allow_common_prompts(driver)
        self.fill_draft_text(driver, draft)
        if publish:
            self.tap_publish(driver)
            LOGGER.info("Publish button tapped.")
        else:
            LOGGER.info("Draft prepared. Review on phone and publish manually if everything looks right.")

    def push_images(self, images: list[Path]) -> list[str]:
        remote_paths = []
        for image in images:
            remote_path = push_image_to_gallery(image, DEFAULT_ALBUM_DIR, self.config.device_name)
            LOGGER.info("Pushed image to gallery: %s", remote_path)
            remote_paths.append(remote_path)
        return remote_paths

    def open_shared_image(self, remote_path: str) -> None:
        adb_command = [resolve_adb()]
        if self.config.device_name:
            adb_command += ["-s", self.config.device_name]
        shared_uri = self.find_media_content_uri(remote_path) or f"file://{remote_path}"
        mime_type, _ = mimetypes.guess_type(remote_path)
        subprocess.run(
            adb_command
            + [
                "shell",
                "am",
                "start",
                "-a",
                "android.intent.action.SEND",
                "-t",
                mime_type or "image/*",
                "--eu",
                "android.intent.extra.STREAM",
                shared_uri,
                "-f",
                "1",
                "-p",
                self.config.app_package,
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        time.sleep(self.config.page_load_wait_seconds)

    def find_media_content_uri(self, remote_path: str) -> str:
        adb_command = [resolve_adb()]
        if self.config.device_name:
            adb_command += ["-s", self.config.device_name]
        normalized = normalize_android_storage_path(remote_path)
        basename = Path(remote_path).name
        for _ in range(5):
            try:
                result = subprocess.run(
                    adb_command
                    + [
                        "shell",
                        "content",
                        "query",
                        "--uri",
                        "content://media/external/images/media",
                        "--projection",
                        "_id:_data",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                )
            except Exception:
                LOGGER.debug("Could not query media store for %s.", remote_path, exc_info=True)
                return ""

            for line in result.stdout.splitlines():
                match = re.search(r"_id=(\d+).*?_data=([^\r\n]+)", line)
                if not match:
                    continue
                media_id, media_path = match.groups()
                if media_path == normalized or media_path.endswith("/" + basename):
                    uri = f"content://media/external/images/media/{media_id}"
                    LOGGER.info("Using media content URI: %s", uri)
                    return uri
            time.sleep(1)
        LOGGER.warning("Could not find media content URI for %s. Falling back to file URI.", remote_path)
        return ""

    def open_publish_entry(self, driver: object) -> None:
        publish_button = self._find_first(
            driver,
            [
                (By.XPATH, "//*[@clickable='true' and (@text='+' or @content-desc='+')]"),
                (By.XPATH, "//*[@clickable='true' and (contains(@text, '发布') or contains(@content-desc, '发布'))]"),
                (By.XPATH, "//*[@clickable='true' and (contains(@text, '创作') or contains(@content-desc, '创作'))]"),
                (By.XPATH, "//*[@clickable='true' and (contains(@text, '发笔记') or contains(@content-desc, '发笔记'))]"),
            ],
        )
        if publish_button is not None:
            publish_button.click()
        else:
            size = driver.get_window_size()
            driver.tap([(int(size["width"] * 0.5), int(size["height"] * 0.94))], 150)
        time.sleep(self.config.page_load_wait_seconds)

    def allow_common_prompts(self, driver: object) -> None:
        for _ in range(3):
            button = self._find_first(
                driver,
                [
                    (By.XPATH, "//*[contains(@text, '允许') and @clickable='true']"),
                    (By.XPATH, "//*[contains(@text, '同意') and @clickable='true']"),
                    (By.XPATH, "//*[contains(@text, '知道了') and @clickable='true']"),
                    (By.XPATH, "//*[contains(@text, '确定') and @clickable='true']"),
                ],
            )
            if button is None:
                return
            button.click()
            time.sleep(1)

    def select_images(self, driver: object, count: int) -> None:
        album = self._find_first(
            driver,
            [
                (By.XPATH, "//*[contains(@text, 'XHSMonitor') and @clickable='true']"),
                (By.XPATH, "//*[contains(@content-desc, 'XHSMonitor') and @clickable='true']"),
            ],
        )
        if album is not None:
            album.click()
            time.sleep(1)

        image_candidates = self.image_candidates(driver)
        if not image_candidates:
            LOGGER.warning("No image candidates found. Leaving phone on picker for manual selection.")
            return

        for element in image_candidates[:count]:
            element.click()
            time.sleep(0.5)

    def image_candidates(self, driver: object) -> list[object]:
        locators = [
            (By.XPATH, "//*[@clickable='true' and (contains(@content-desc, '图片') or contains(@content-desc, '照片'))]"),
            (By.XPATH, "//*[@class='android.widget.ImageView' and @clickable='true']"),
            (By.XPATH, "//*[@clickable='true' and @displayed='true']"),
        ]
        for by, value in locators:
            try:
                candidates = list(driver.find_elements(by, value))
            except Exception:
                candidates = []
            filtered = [item for item in candidates if self.is_picker_candidate(item)]
            if filtered:
                return filtered
        return []

    def is_picker_candidate(self, element: object) -> bool:
        try:
            rect = element.rect
            text = " ".join((element.get_attribute("text") or "", element.get_attribute("content-desc") or ""))
        except Exception:
            return False
        if any(token in text for token in ("取消", "下一步", "预览", "完成", "相册")):
            return False
        return rect.get("width", 0) >= 80 and rect.get("height", 0) >= 80 and rect.get("y", 0) > 120

    def tap_next(self, driver: object) -> None:
        for label in ("下一步", "完成", "确定"):
            button = self._find_first(
                driver,
                [
                    (By.XPATH, f"//*[contains(@text, '{label}') and @clickable='true']"),
                    (By.XPATH, f"//*[contains(@content-desc, '{label}') and @clickable='true']"),
                ],
            )
            if button is not None:
                button.click()
                time.sleep(self.config.page_load_wait_seconds)
                return
        LOGGER.warning("Could not find next button. Continue manually from the phone.")

    def fill_draft_text(self, driver: object, draft: NoteDraft) -> None:
        try:
            fields = list(driver.find_elements(By.CLASS_NAME, "android.widget.EditText"))
        except Exception:
            fields = []

        if not fields:
            LOGGER.warning("Could not find text fields. Fill title/body manually on the phone.")
            return

        if len(fields) >= 2:
            self.enter_text(driver, fields[0], draft.title)
            time.sleep(0.5)
            self.enter_text(driver, fields[1], draft.composed_body)
        else:
            self.enter_text(driver, fields[0], format_single_field_text(draft))
        time.sleep(1)

    def enter_text(self, driver: object, field: object, text: str) -> None:
        field.click()
        self.clear_field(field)
        if self.paste_text(driver, field, text):
            return
        field.click()
        field.send_keys(text)
        self.warn_if_text_looks_corrupt(field)

    def clear_field(self, field: object) -> None:
        try:
            field.clear()
        except Exception:
            LOGGER.debug("Could not clear field before entering text.", exc_info=True)

    def paste_text(self, driver: object, field: object, text: str) -> bool:
        if not text:
            return True
        try:
            driver.set_clipboard_text(text)
        except Exception:
            LOGGER.debug("Appium clipboard text set failed.", exc_info=True)
            return False

        try:
            driver.press_keycode(279)
        except Exception:
            if not self.adb_paste_keyevent():
                return False
        time.sleep(0.5)
        return not self.warn_if_text_looks_corrupt(field)

    def adb_paste_keyevent(self) -> bool:
        adb_command = [resolve_adb()]
        if self.config.device_name:
            adb_command += ["-s", self.config.device_name]
        try:
            subprocess.run(
                adb_command + ["shell", "input", "keyevent", "279"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
        except Exception:
            LOGGER.debug("Could not trigger paste with adb keyevent.", exc_info=True)
            return False
        return True

    def warn_if_text_looks_corrupt(self, field: object) -> bool:
        try:
            value = field.get_attribute("text") or ""
        except Exception:
            return False
        if "?" in value:
            LOGGER.warning("Entered text contains '?'. This can indicate an Android input encoding problem.")
            return True
        return False

    def tap_publish(self, driver: object) -> None:
        self.hide_keyboard(driver)
        for label in ("发布笔记", "发布"):
            button = self._find_first(
                driver,
                [
                    (By.XPATH, f"//*[contains(@text, '{label}') and @clickable='true']"),
                    (By.XPATH, f"//*[contains(@content-desc, '{label}') and @clickable='true']"),
                ],
            )
            if button is not None:
                button.click()
                time.sleep(self.config.page_load_wait_seconds)
                return
        size = driver.get_window_size()
        driver.tap([(int(size["width"] * 0.67), int(size["height"] * 0.88))], 150)
        time.sleep(self.config.page_load_wait_seconds)

    def hide_keyboard(self, driver: object) -> None:
        try:
            driver.hide_keyboard()
        except Exception:
            try:
                driver.press_keycode(4)
            except Exception:
                LOGGER.debug("Could not hide keyboard.", exc_info=True)


class FixedPortPublishAssistant(PublishDraftAssistant):
    def __init__(
        self,
        config,
        system_port: int = 0,
        mjpeg_server_port: int = 0,
        init_device: bool = False,
    ) -> None:
        super().__init__(config)
        self.system_port = system_port
        self.mjpeg_server_port = mjpeg_server_port
        self.init_device = init_device

    def _create_driver(self) -> object:
        if not self.system_port and not self.mjpeg_server_port:
            return super()._create_driver()

        try:
            from appium import webdriver
            from appium.options.android import UiAutomator2Options
        except ImportError as exc:
            raise AppiumUnavailableError(
                "Appium-Python-Client is not installed. Run: python -m pip install -r requirements.txt"
            ) from exc

        options_dict = config_to_capabilities(self.config)
        if self.system_port:
            options_dict["systemPort"] = self.system_port
        if self.mjpeg_server_port:
            options_dict["mjpegServerPort"] = self.mjpeg_server_port
        if self.init_device:
            options_dict["skipDeviceInitialization"] = False
            options_dict["androidInstallTimeout"] = 300000
        options = UiAutomator2Options().load_capabilities(options_dict)
        return webdriver.Remote(self.config.appium_server_url, options=options)


def format_tags(tags: list[str]) -> str:
    cleaned = []
    for tag in tags:
        value = tag.strip().lstrip("#")
        if value:
            cleaned.append(f"#{value}")
    return " ".join(cleaned)


def normalize_android_storage_path(path: str) -> str:
    if path.startswith("/sdcard/"):
        return "/storage/emulated/0/" + path.removeprefix("/sdcard/")
    return path


def format_single_field_text(draft: NoteDraft) -> str:
    parts = [draft.title.strip(), draft.composed_body]
    return "\n\n".join(part for part in parts if part)


def parse_csv_values(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]


def parse_image_paths(value: str) -> list[Path]:
    images = [Path(item.strip()) for item in value.replace("，", ",").split(",") if item.strip()]
    if not images:
        raise ValueError("At least one image is required.")
    return images


def manifest_text(draft: NoteDraft) -> str:
    return "\n".join([draft.title.strip(), draft.composed_body, ",".join(str(path) for path in draft.images)])


def confirmation_token(draft: NoteDraft) -> str:
    digest = hashlib.sha256(manifest_text(draft).encode("utf-8")).hexdigest()[:12]
    return f"{CONFIRM_TOKEN_PREFIX}-{digest}"


def print_manifest(draft: NoteDraft) -> str:
    token = confirmation_token(draft)
    print("Draft title:", draft.title)
    print("Draft body:", draft.composed_body)
    print("Images:", ", ".join(str(path) for path in draft.images))
    print("Confirm token:", token)
    return token


def draft_from_manifest(path: str | Path) -> NoteDraft:
    with Path(path).open("r", encoding="utf-8") as handle:
        raw = json.load(handle)
    return NoteDraft(
        images=parse_image_paths(",".join(str(item) for item in raw.get("images", []))),
        title=str(raw.get("title") or "").strip(),
        body=str(raw.get("body") or "").strip(),
        tags=[str(tag).strip() for tag in raw.get("tags", []) if str(tag).strip()],
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare a Xiaohongshu image-note draft. It only publishes with a token.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml.")
    parser.add_argument("--images", default="", help="Comma-separated local image paths.")
    parser.add_argument("--title", default="", help="Draft title.")
    parser.add_argument("--body", default="", help="Draft body text.")
    parser.add_argument("--tags", default="", help="Comma-separated tags.")
    parser.add_argument("--device", default="", help="ADB/Appium device serial.")
    parser.add_argument("--appium-url", default="", help="Override Appium server URL.")
    parser.add_argument("--system-port", type=int, default=0, help="UiAutomator2 systemPort for multi-device runs.")
    parser.add_argument("--mjpeg-server-port", type=int, default=0, help="UiAutomator2 MJPEG server port.")
    parser.add_argument(
        "--init-device",
        action="store_true",
        help="Let Appium initialize helper apps such as io.appium.settings for clipboard text input.",
    )
    parser.add_argument("--publish", action="store_true", help="Tap final publish after preparing the draft.")
    parser.add_argument("--confirm-token", default="", help="Required token when --publish is used.")
    parser.add_argument("--skip-push", action="store_true", help="Do not push images before opening the publisher.")
    parser.add_argument(
        "--fill-current-editor",
        action="store_true",
        help="Fill the currently open Xiaohongshu editor instead of opening images/share flow.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and print the draft without touching the phone.")
    parser.add_argument("--manifest-json", default="", help="Read draft fields from a UTF-8 JSON manifest file.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.manifest_json:
        draft = draft_from_manifest(args.manifest_json)
    else:
        if not args.images or not args.title:
            raise ValueError("--images and --title are required unless --manifest-json is used.")
        draft = NoteDraft(
            images=parse_image_paths(args.images),
            title=args.title.strip(),
            body=args.body.strip(),
            tags=parse_csv_values(args.tags),
        )
    if args.dry_run:
        print_manifest(draft)
        return 0

    expected_token = confirmation_token(draft)
    if args.publish and args.confirm_token != expected_token:
        raise ValueError(f"--publish requires --confirm-token {expected_token}")

    config = load_config(args.config)
    if args.device or args.appium_url:
        config = replace(
            config,
            device_name=args.device or config.device_name,
            appium_server_url=(args.appium_url or config.appium_server_url).rstrip("/"),
        )
    configure_logging(config.output_dir)
    assistant = FixedPortPublishAssistant(config, args.system_port, args.mjpeg_server_port, args.init_device)
    with assistant.session() as driver:
        if args.fill_current_editor:
            assistant.fill_draft_text(driver, draft)
            if args.publish:
                assistant.tap_publish(driver)
        else:
            assistant.prepare_draft(driver, draft, skip_push=args.skip_push, publish=args.publish)
    return 0
