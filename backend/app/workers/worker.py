"""RQ worker that also looks after runs which never reached the queue or lost their worker."""

import logging
from typing import Any

from rq import Worker
from rq.exceptions import StopRequested
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import get_engine
from app.services.assessments import recover_runs
from app.workers.queue import QueueUnavailableError, enqueue_assessment

log = logging.getLogger(__name__)

RECOVERY_INTERVAL_SECONDS = 60


class AssessmentWorker(Worker):
    """RQ calls `run_maintenance_tasks` before the first job and then again after each interval,
    in the main thread and between jobs, so the recovery never competes with a fork."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("maintenance_interval", RECOVERY_INTERVAL_SECONDS)
        # The worker wakes up after worker_ttl - 15 seconds without a job.
        kwargs.setdefault("worker_ttl", RECOVERY_INTERVAL_SECONDS + 15)
        super().__init__(*args, **kwargs)

    def run_maintenance_tasks(self) -> None:
        super().run_maintenance_tasks()  # type: ignore[no-untyped-call]
        self.recover()

    def recover(self) -> None:
        try:
            added = [run_id for run_id in recover_runs() if enqueue_assessment(run_id, self.connection)]
            if added:
                log.info("queued %d waiting runs from the database", len(added))
        except StopRequested:
            raise  # SIGTERM arrived meanwhile
        except (SQLAlchemyError, QueueUnavailableError) as exc:
            log.warning("recovery skipped, next attempt in the next interval: %s", type(exc).__name__)
        finally:
            # Jobs run in forked processes, which must not inherit open database connections.
            get_engine().dispose()
