"""Functions called by the queue. Arguments must be JSON values."""

import uuid

from app.services.assessments import execute_run


def run_assessment(run_id: str) -> None:
    execute_run(uuid.UUID(run_id))
