from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .appium_client import XhsAppiumMonitor
from .config import load_config
from .logging_utils import configure_logging
from .storage import SnapshotStore

LOGGER = logging.getLogger(__name__)


def run_once(
    config_path: str | Path = "config.yaml",
    account_override: str | None = None,
    collect_self_metrics: bool = False,
    monitor_accounts: bool = True,
) -> int:
    config = load_config(config_path)
    configure_logging(config.output_dir)

    if account_override:
        accounts = [account_override]
    elif monitor_accounts:
        accounts = config.accounts
    else:
        accounts = []
    if monitor_accounts and not accounts:
        raise ValueError("config.yaml must contain at least one account in 'accounts' when account monitoring is enabled.")
    store = SnapshotStore(config.output_dir)
    monitor = XhsAppiumMonitor(config)

    failures = 0
    with monitor.session() as driver:
        if collect_self_metrics:
            try:
                snapshot = monitor.collect_self_metrics(driver)
                changes = store.save_self_metrics(snapshot)
                if changes:
                    for change in changes:
                        LOGGER.info(
                            "SELF_METRIC_CHANGE field=%s old=%s new=%s",
                            change["field_name"],
                            change["old_value"],
                            change["new_value"],
                        )
                else:
                    LOGGER.info("No self metric changes detected.")
            except Exception:
                failures += 1
                LOGGER.exception("Failed to collect self metrics.")

        for account in accounts:
            try:
                snapshot = monitor.collect_account(driver, account)
                changes = store.save(snapshot)
                if changes:
                    for change in changes:
                        LOGGER.info(
                            "CHANGE account=%s field=%s old=%s new=%s",
                            account,
                            change["field_name"],
                            change["old_value"],
                            change["new_value"],
                        )
                else:
                    LOGGER.info("No changes detected for account=%s", account)
            except Exception:
                failures += 1
                LOGGER.exception("Failed to collect account=%s", account)

    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Monitor public Xiaohongshu profile information via Appium.")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml.")
    parser.add_argument("--once", action="store_true", help="Run one collection pass.")
    parser.add_argument("--account", help="Run one collection pass for a single profile URL or Xiaohongshu ID.")
    parser.add_argument("--self", action="store_true", help="Record following, followers, comments, and favorites for the logged-in account.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.once and not args.account and not args.self:
        parser.error("Use --once, --account, or --self. For scheduled monitoring, run python scheduler.py.")

    return run_once(args.config, args.account, args.self, monitor_accounts=args.once or bool(args.account))
