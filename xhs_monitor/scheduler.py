from __future__ import annotations

import argparse
import logging
import signal
import time

from .config import load_config
from .logging_utils import configure_logging
from .monitor import run_once

LOGGER = logging.getLogger(__name__)
STOP = False


def _handle_stop(signum: int, frame: object) -> None:
    global STOP
    STOP = True
    LOGGER.info("Received stop signal %s; scheduler will exit after current wait.", signum)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Xiaohongshu Appium monitor on a fixed interval.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml.")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    configure_logging(config.output_dir)

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    interval_seconds = config.interval_minutes * 60
    LOGGER.info("Starting scheduler. interval_minutes=%s", config.interval_minutes)

    while not STOP:
        started = time.time()
        try:
            exit_code = run_once(args.config)
            if exit_code:
                LOGGER.warning("Monitor run finished with failures.")
        except Exception:
            LOGGER.exception("Monitor run crashed; scheduler will retry next interval.")

        elapsed = time.time() - started
        wait_seconds = max(1, interval_seconds - int(elapsed))
        LOGGER.info("Next run in %s seconds.", wait_seconds)
        for _ in range(wait_seconds):
            if STOP:
                break
            time.sleep(1)

    LOGGER.info("Scheduler stopped.")
    return 0
