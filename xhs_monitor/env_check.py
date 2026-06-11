from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    checks = [
        check_command("python", [sys.executable, "--version"]),
        check_adb_devices(),
        check_command("appium", [resolve_command("appium"), "--version"]),
        check_appium_driver(),
        check_python_package("appium", "Appium-Python-Client"),
        check_python_package("yaml", "PyYAML"),
    ]

    print()
    if all(checks):
        print("Environment looks ready.")
        return 0

    print("Environment is not ready yet.")
    print("Install or fix missing pieces:")
    print("  python -m pip install -r requirements.txt")
    print("  npm install -g appium@2.19.0")
    print("  appium.cmd driver install uiautomator2@4.2.3")
    print("  Confirm USB debugging authorization on the phone")
    return 1


def check_command(label: str, command: list[str]) -> bool:
    executable = command[0]
    if not Path(executable).exists() and shutil.which(executable) is None and executable != sys.executable:
        print(f"[FAIL] {label}: command not found ({executable})")
        return False
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
    except Exception as exc:
        print(f"[FAIL] {label}: {exc}")
        return False
    status = "OK" if result.returncode == 0 else "FAIL"
    output = (result.stdout or result.stderr).strip().splitlines()
    detail = output[0] if output else f"exit code {result.returncode}"
    print(f"[{status}] {label}: {detail}")
    return result.returncode == 0


def check_python_package(import_name: str, package_name: str) -> bool:
    try:
        __import__(import_name)
    except ImportError:
        print(f"[FAIL] {package_name}: not installed")
        return False
    print(f"[OK] {package_name}: installed")
    return True


def check_adb_devices() -> bool:
    adb = resolve_command("adb")
    result = run_command([adb, "devices"])
    if result is None:
        print(f"[FAIL] adb: command not found ({adb})")
        return False

    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    devices = [line.split() for line in lines[1:] if len(line.split()) >= 2]
    ready = [parts[0] for parts in devices if parts[1] == "device"]
    unauthorized = [parts[0] for parts in devices if parts[1] == "unauthorized"]

    if ready:
        print(f"[OK] adb: device authorized ({', '.join(ready)})")
        return True
    if unauthorized:
        print(f"[FAIL] adb: device unauthorized ({', '.join(unauthorized)}). Confirm USB debugging on the phone.")
        return False

    print("[FAIL] adb: no authorized Android device found")
    return False


def check_appium_driver() -> bool:
    appium = resolve_command("appium")
    result = run_command([appium, "driver", "list", "--installed"])
    if result is None or result.returncode != 0:
        print("[FAIL] UiAutomator2 driver: could not list installed Appium drivers")
        return False
    output = f"{result.stdout}\n{result.stderr}".lower()
    if "uiautomator2" not in output:
        print("[FAIL] UiAutomator2 driver: not installed. Run: appium.cmd driver install uiautomator2@4.2.3")
        return False
    print("[OK] UiAutomator2 driver: installed")
    return True


def run_command(command: list[str]) -> subprocess.CompletedProcess[str] | None:
    executable = command[0]
    if not Path(executable).exists() and shutil.which(executable) is None and executable != sys.executable:
        return None
    try:
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
    except Exception:
        return None


def resolve_command(name: str) -> str:
    if name == "adb":
        local_sdk = Path(__file__).resolve().parents[1] / ".tools" / "android-sdk" / "platform-tools"
        for filename in ("adb.exe", "adb"):
            local_adb = local_sdk / filename
            if local_adb.exists():
                return str(local_adb)

    if name == "appium":
        appium_cmd = shutil.which("appium.cmd")
        if appium_cmd:
            return appium_cmd

    return name
