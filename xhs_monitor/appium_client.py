from __future__ import annotations

import logging
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

try:
    from selenium.common.exceptions import NoSuchElementException, WebDriverException
    from selenium.webdriver.common.by import By
except ImportError:
    class NoSuchElementException(Exception):
        pass

    class WebDriverException(Exception):
        pass

    class By:
        XPATH = "xpath"
        ID = "id"
        CLASS_NAME = "class name"

from .config import MonitorConfig, config_to_capabilities
from .extractor import parse_profile_source, parse_self_metrics_source
from .models import ProfileSnapshot, SelfMetricsSnapshot

LOGGER = logging.getLogger(__name__)


class AppiumUnavailableError(RuntimeError):
    pass


class XhsAppiumMonitor:
    def __init__(self, config: MonitorConfig) -> None:
        self.config = config

    @contextmanager
    def session(self) -> Iterator[object]:
        driver = self._create_driver()
        try:
            yield driver
        finally:
            try:
                driver.quit()
            except Exception:
                LOGGER.debug("Failed to quit Appium driver cleanly.", exc_info=True)

    def _create_driver(self) -> object:
        try:
            from appium import webdriver
            from appium.options.android import UiAutomator2Options
            import selenium  # noqa: F401
        except ImportError as exc:
            raise AppiumUnavailableError(
                "Appium-Python-Client is not installed. Run: python -m pip install -r requirements.txt"
            ) from exc

        options = UiAutomator2Options().load_capabilities(config_to_capabilities(self.config))
        try:
            return webdriver.Remote(self.config.appium_server_url, options=options)
        except WebDriverException as exc:
            raise AppiumUnavailableError(
                f"Could not connect to Appium at {self.config.appium_server_url}. "
                "Start Appium with: appium --base-path /"
            ) from exc

    def collect_account(self, driver: object, account_input: str) -> ProfileSnapshot:
        LOGGER.info("Collecting account: %s", account_input)
        self.open_profile(driver, account_input)
        self.wait_for_page(driver)
        page_source = self.collect_scrolled_source(driver)
        snapshot = parse_profile_source(account_input, page_source)
        LOGGER.info(
            "Collected account=%s nickname=%s xhs_id=%s following=%s followers=%s likes_collects=%s",
            account_input,
            snapshot.nickname or "-",
            snapshot.xhs_id or "-",
            snapshot.following_count or "-",
            snapshot.followers_count or "-",
            snapshot.likes_collects_count or "-",
        )
        return snapshot

    def collect_self_metrics(self, driver: object, account_input: str = "self") -> SelfMetricsSnapshot:
        LOGGER.info("Collecting self metrics.")
        self.open_self_profile(driver)
        self.wait_for_page(driver)
        page_source = self.collect_scrolled_source(driver)
        snapshot = parse_self_metrics_source(page_source, account_input=account_input)
        LOGGER.info(
            "Collected self metrics following=%s followers=%s comments=%s favorites=%s",
            snapshot.following_count or "-",
            snapshot.followers_count or "-",
            snapshot.comments_count or "-",
            snapshot.favorites_count or "-",
        )
        return snapshot

    def open_self_profile(self, driver: object) -> None:
        self._open_app(driver)
        profile_tab = self._find_first(
            driver,
            [
                (By.XPATH, "//*[@clickable='true' and (@text='我' or @content-desc='我')]"),
                (By.XPATH, "//*[@clickable='true' and (contains(@text, '我的') or contains(@content-desc, '我的'))]"),
                (By.XPATH, "//*[@clickable='true' and (contains(@text, 'Me') or contains(@content-desc, 'Me'))]"),
                (By.XPATH, "//*[@clickable='true' and (contains(@text, 'Profile') or contains(@content-desc, 'Profile'))]"),
            ],
        )
        if profile_tab is None:
            LOGGER.warning("Could not find self profile tab; collecting metrics from current page.")
            return
        profile_tab.click()
        time.sleep(self.config.page_load_wait_seconds)

    def open_profile(self, driver: object, account_input: str) -> None:
        if account_input.lower().startswith(("http://", "https://", "xhsdiscover://")):
            if self._open_deep_link(driver, account_input):
                return
        self._open_app(driver)
        self._search_account(driver, account_input)

    def _open_deep_link(self, driver: object, url: str) -> bool:
        try:
            if hasattr(driver, "execute_script"):
                driver.execute_script(
                    "mobile: deepLink",
                    {"url": url, "package": self.config.app_package},
                )
                time.sleep(self.config.page_load_wait_seconds)
                return True
        except Exception:
            LOGGER.info("Appium deepLink failed, trying adb intent.", exc_info=True)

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
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=15)
            time.sleep(self.config.page_load_wait_seconds)
            return True
        except (OSError, subprocess.SubprocessError):
            LOGGER.info("adb deep link failed; falling back to in-app search.", exc_info=True)
            return False

    def _open_app(self, driver: object) -> None:
        try:
            if hasattr(driver, "activate_app"):
                driver.activate_app(self.config.app_package)
            time.sleep(self.config.page_load_wait_seconds)
        except Exception:
            LOGGER.debug("activate_app failed; continuing with current app state.", exc_info=True)
        self._launch_app_with_adb()

    def _launch_app_with_adb(self) -> None:
        command = [resolve_adb()]
        if self.config.device_name:
            command += ["-s", self.config.device_name]
        command += ["shell", "monkey", "-p", self.config.app_package, "-c", "android.intent.category.LAUNCHER", "1"]
        try:
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=15)
            time.sleep(self.config.page_load_wait_seconds)
        except (OSError, subprocess.SubprocessError):
            LOGGER.debug("adb monkey app launch failed.", exc_info=True)

    def _search_account(self, driver: object, account_input: str) -> None:
        search_button = self._find_first(
            driver,
            [
                (By.XPATH, "//*[contains(@text, '搜索') or contains(@content-desc, '搜索')]"),
                (By.ID, f"{self.config.app_package}:id/search"),
            ],
        )
        if search_button is None:
            raise RuntimeError("Could not find Xiaohongshu search entry. Open the app manually and retry.")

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
        input_box.send_keys(account_input)
        self._press_enter(driver)
        time.sleep(self.config.page_load_wait_seconds)

        user_tab = self._find_first(
            driver,
            [
                (By.XPATH, "//*[contains(@text, '用户')]"),
                (By.XPATH, "//*[contains(@text, '账号')]"),
            ],
        )
        if user_tab is not None:
            user_tab.click()
            time.sleep(1)

        result = self._find_first(
            driver,
            [
                (By.XPATH, f"//*[contains(@text, '{account_input}') or contains(@content-desc, '{account_input}')]"),
                (By.XPATH, "//*[@clickable='true' and (contains(@text, '关注') or contains(@content-desc, '关注'))]"),
            ],
        )
        if result is not None:
            result.click()
            time.sleep(self.config.page_load_wait_seconds)

    def _press_enter(self, driver: object) -> None:
        try:
            driver.press_keycode(66)
        except Exception:
            LOGGER.debug("press_keycode ENTER failed.", exc_info=True)

    def wait_for_page(self, driver: object) -> None:
        time.sleep(self.config.page_load_wait_seconds)

    def collect_scrolled_source(self, driver: object) -> str:
        sources = [self.get_page_source(driver)]
        for _ in range(self.config.max_scrolls):
            if not self._scroll_down(driver):
                break
            time.sleep(1)
            sources.append(self.get_page_source(driver))
        return "<root>" + "".join(strip_xml_declaration(source) for source in sources) + "</root>"

    def get_page_source(self, driver: object) -> str:
        adb_source = self._dump_page_source_with_adb()
        if adb_source:
            return adb_source
        return driver.page_source

    def _dump_page_source_with_adb(self) -> str:
        command = [resolve_adb()]
        if self.config.device_name:
            command += ["-s", self.config.device_name]
        dump_path = "/sdcard/window_dump.xml"
        try:
            subprocess.run(
                command + ["shell", "uiautomator", "dump", dump_path],
                check=True,
                capture_output=True,
                text=True,
                timeout=20,
            )
            result = subprocess.run(
                command + ["exec-out", "cat", dump_path],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            LOGGER.debug("ADB uiautomator dump failed; falling back to Appium page_source.", exc_info=True)
            return ""

        source = result.stdout.strip()
        if "<hierarchy" not in source:
            return ""
        return source

    def _scroll_down(self, driver: object) -> bool:
        try:
            size = driver.get_window_size()
            width = int(size["width"])
            height = int(size["height"])
            driver.swipe(width // 2, int(height * 0.78), width // 2, int(height * 0.32), 500)
            return True
        except Exception:
            LOGGER.debug("Scroll failed.", exc_info=True)
            return False

    def _find_first(self, driver: object, locators: list[tuple[str, str]]) -> object | None:
        for by, value in locators:
            try:
                element = driver.find_element(by, value)
                if element:
                    return element
            except NoSuchElementException:
                continue
            except Exception:
                LOGGER.debug("Locator failed: %s=%s", by, value, exc_info=True)
        return None


def strip_xml_declaration(source: str) -> str:
    import re

    return re.sub(r"<\?xml[^>]*\?>", "", source).strip()


def resolve_adb() -> str:
    adb = shutil.which("adb")
    if adb:
        return adb

    project_sdk = Path(__file__).resolve().parents[1] / ".tools" / "android-sdk" / "platform-tools"
    for filename in ("adb.exe", "adb"):
        project_adb = project_sdk / filename
        if project_adb.exists():
            return str(project_adb)

    return "adb"
