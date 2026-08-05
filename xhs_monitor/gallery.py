from __future__ import annotations

import argparse
import mimetypes
import shutil
import subprocess
from pathlib import Path


DEFAULT_ALBUM_DIR = "/sdcard/Pictures/XHSMonitor"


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


def shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def remote_gallery_path(local_path: Path, album_dir: str = DEFAULT_ALBUM_DIR) -> str:
    return f"{album_dir.rstrip('/')}/{local_path.name}"


def push_image_to_gallery(
    local_image: str | Path,
    album_dir: str = DEFAULT_ALBUM_DIR,
    device_name: str = "",
) -> str:
    image_path = Path(local_image).expanduser().resolve()
    if not image_path.exists():
        raise FileNotFoundError(f"Image file not found: {image_path}")
    if not image_path.is_file():
        raise ValueError(f"Image path is not a file: {image_path}")

    mime_type, _ = mimetypes.guess_type(str(image_path))
    if not (mime_type or "").startswith("image/"):
        raise ValueError(f"File does not look like an image: {image_path}")

    adb = resolve_adb()
    adb_command = [adb]
    if device_name:
        adb_command += ["-s", device_name]
    remote_path = remote_gallery_path(image_path, album_dir)

    subprocess.run(adb_command + ["shell", "mkdir", "-p", album_dir], check=True)
    subprocess.run(adb_command + ["push", str(image_path), remote_path], check=True)
    subprocess.run(
        adb_command
        + [
            "shell",
            "am",
            "broadcast",
            "-a",
            "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
            "-d",
            f"file://{remote_path}",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return remote_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Push an image to the connected Android phone gallery.")
    parser.add_argument("image", help="Local image path.")
    parser.add_argument("--album-dir", default=DEFAULT_ALBUM_DIR, help="Remote gallery directory on the phone.")
    parser.add_argument("--device", default="", help="ADB device serial.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    remote_path = push_image_to_gallery(args.image, args.album_dir, args.device)
    print(f"Pushed image to gallery: {remote_path}")
    return 0
