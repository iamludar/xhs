from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_CONFIG_PATH = Path("config.yaml")


@dataclass(frozen=True)
class MonitorConfig:
    accounts: list[str]
    interval_minutes: int
    device_name: str
    appium_server_url: str
    app_package: str
    app_activity: str
    output_dir: Path
    new_command_timeout_seconds: int
    android_install_timeout_seconds: int
    uiautomator2_server_launch_timeout_seconds: int
    page_load_wait_seconds: int
    max_scrolls: int
    skip_server_installation: bool
    skip_device_initialization: bool


def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> MonitorConfig:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path.resolve()}")

    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("PyYAML is not installed. Run: python -m pip install -r requirements.txt") from exc

    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    accounts = raw.get("accounts") or []
    if isinstance(accounts, str):
        accounts = [accounts]
    accounts = [str(account).strip() for account in accounts if str(account).strip()]

    if not accounts:
        raise ValueError("config.yaml must contain at least one account in 'accounts'.")

    output_dir = Path(str(raw.get("output_dir") or "data"))

    return MonitorConfig(
        accounts=accounts,
        interval_minutes=max(1, int(raw.get("interval_minutes") or 30)),
        device_name=str(raw.get("device_name") or "").strip(),
        appium_server_url=str(raw.get("appium_server_url") or "http://127.0.0.1:4723").rstrip("/"),
        app_package=str(raw.get("app_package") or "com.xingin.xhs").strip(),
        app_activity=str(raw.get("app_activity") or "").strip(),
        output_dir=output_dir,
        new_command_timeout_seconds=max(60, int(raw.get("new_command_timeout_seconds") or 300)),
        android_install_timeout_seconds=max(60, int(raw.get("android_install_timeout_seconds") or 180)),
        uiautomator2_server_launch_timeout_seconds=max(
            30, int(raw.get("uiautomator2_server_launch_timeout_seconds") or 90)
        ),
        page_load_wait_seconds=max(1, int(raw.get("page_load_wait_seconds") or 4)),
        max_scrolls=max(0, int(raw.get("max_scrolls") or 3)),
        skip_server_installation=bool(raw.get("skip_server_installation", True)),
        skip_device_initialization=bool(raw.get("skip_device_initialization", True)),
    )


def config_to_capabilities(config: MonitorConfig) -> dict[str, Any]:
    options: dict[str, Any] = {
        "platformName": "Android",
        "automationName": "UiAutomator2",
        "noReset": True,
        "newCommandTimeout": config.new_command_timeout_seconds,
        "androidInstallTimeout": config.android_install_timeout_seconds * 1000,
        "uiautomator2ServerLaunchTimeout": config.uiautomator2_server_launch_timeout_seconds * 1000,
        "appPackage": config.app_package,
    }
    if config.skip_server_installation:
        options["skipServerInstallation"] = True
    if config.skip_device_initialization:
        options["skipDeviceInitialization"] = True
    if config.app_activity:
        options["appActivity"] = config.app_activity
    if config.device_name:
        options["udid"] = config.device_name
        options["deviceName"] = config.device_name
    else:
        options["deviceName"] = "Android"
    return options
