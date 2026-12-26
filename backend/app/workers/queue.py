"""Redis queue for assessment runs. The database stays the source of truth: a lost queue entry is
found again by the recovery of the worker, a duplicate entry has no effect."""

import uuid

from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Retry
from rq.exceptions import DuplicateJobError, NoSuchJobError
from rq.job import Job, JobStatus
from rq.serializers import JSONSerializer

from app.core.config import get_settings

QUEUE_NAME = "assessments"
RUN_JOB = "app.workers.jobs.run_assessment"

_PENDING = frozenset({JobStatus.QUEUED, JobStatus.STARTED, JobStatus.SCHEDULED, JobStatus.DEFERRED})


class QueueUnavailableError(Exception):
    """Redis cannot be reached."""


def connect() -> Redis:
    # Short timeouts: an API request must not hang because Redis is down. The worker raises
    # socket_timeout itself, because it waits longer for the next job.
    return Redis.from_url(get_settings().redis_url, socket_connect_timeout=2, socket_timeout=5)


def assessment_queue(connection: Redis) -> Queue:
    # JSON instead of pickle: whoever can write to Redis must not be able to run code here.
    return Queue(QUEUE_NAME, connection=connection, serializer=JSONSerializer)


def enqueue_assessment(run_id: uuid.UUID, connection: Redis | None = None) -> bool:
    """Put the run into the queue unless it is already there. False when nothing was added."""
    owned = connection is None
    connection = connection or connect()
    job_id = str(run_id)
    try:
        queue = assessment_queue(connection)
        try:
            job = Job.fetch(job_id, connection=connection, serializer=JSONSerializer)
            if job.get_status() in _PENDING:
                return False
            job.delete()  # finished or failed earlier; the id must be free again
        except NoSuchJobError:
            pass
        queue.enqueue(
            RUN_JOB,
            job_id,
            job_id=job_id,
            unique=True,
            job_timeout=get_settings().job_timeout_seconds,
            # Failed analyses are stored in the database and do not raise. A retry only happens when
            # the database was unreachable; the intervals need the scheduler of the worker.
            retry=Retry(max=3, interval=[10, 60, 300]),
            result_ttl=0,
            failure_ttl=24 * 3600,
            description=f"assessment {job_id}",
        )
    except DuplicateJobError:
        return False
    except RedisError as exc:
        raise QueueUnavailableError(type(exc).__name__) from exc
    finally:
        if owned:
            connection.close()
    return True
