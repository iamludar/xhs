from __future__ import annotations

import argparse
import logging
from pathlib import Path

from xhs_monitor.dashboard import create_app
from xhs_monitor.logging_utils import configure_logging
from xhs_monitor.storage import CrmStore

LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve the lead conversion kanban board.")
    parser.add_argument("--data-dir", default="data/mutual_20a22a590707", help="Directory holding xhs_monitor.sqlite3.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    data_dir = Path(args.data_dir)
    configure_logging(data_dir)
    store = CrmStore(data_dir)
    app = create_app(store)
    LOGGER.info("Dashboard listening on %s:%s (data dir: %s)", args.host, args.port, data_dir.resolve())
    app.run(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())