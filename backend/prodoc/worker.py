"""Standalone worker: `python -m prodoc.worker`. Run with PRODOC_RUN_WORKER_IN_API=false on the API
so model execution scales independently of the API (plan §12)."""

import asyncio
import logging

from prodoc.core.config import get_settings
from prodoc.core.db import init_db
from prodoc.orchestration.jobs import JobRunner


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_db()
    asyncio.run(JobRunner(get_settings().worker_concurrency).run_forever())


if __name__ == "__main__":
    main()
