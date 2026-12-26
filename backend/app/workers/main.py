"""Worker process: `python -m app.workers.main`.

SIGTERM or SIGINT: finish the current run, then exit. A second signal stops immediately; the
interrupted run is started again by the recovery of the next worker.
"""

import logging
import sys

from redis.exceptions import RedisError
from rq.serializers import JSONSerializer

from app.core.config import get_settings
from app.workers.queue import assessment_queue, connect
from app.workers.worker import AssessmentWorker

log = logging.getLogger("app.workers")


def main() -> int:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    connection = connect()
    try:
        connection.ping()
    except RedisError as exc:
        log.error("Redis is not reachable: %s", type(exc).__name__)
        return 1
    worker = AssessmentWorker(
        [assessment_queue(connection)], connection=connection, serializer=JSONSerializer
    )
    # The scheduler is needed for retries with an interval.
    worker.work(with_scheduler=True, logging_level=settings.log_level)
    return 0


if __name__ == "__main__":
    sys.exit(main())
