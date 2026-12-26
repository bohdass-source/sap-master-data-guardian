"""A small, committed and assessed data set for service-level tests."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import pytest
from app.domain.enums import EntityType, Role, SnapshotKind
from app.models import AssessmentRun, Dataset, DatasetSnapshot, MigrationProfile, User
from app.repositories.snapshots import create_snapshot
from app.schemas.assessments import AssessmentCreate
from app.services.assessments import request_assessment
from app.services.reference_data import sync_reference_data
from sqlalchemy import select
from sqlalchemy.orm import Session

E = EntityType
SECRET_NAME = "Zyxgeheim"

RECORDS = {
    E.BUSINESS_PARTNER: [
        {
            "partner_number": "BP1",
            "partner_type": "PERSON",
            "first_name": "Ada",
            "last_name": SECRET_NAME,
            "street": "=1+1",
            "house_number": "1",
            "postal_code": "00001",
            "city": "Musterort",
            "country": "DE",
            "changed_on": date(2025, 5, 4),
        },
    ],
    E.CONTRACT_ACCOUNT: [
        {
            "account_number": "VK1",
            "partner_number": "BP1",
            "account_category": "01",
            "payment_terms": "Z014",
            "currency": "EUR",
        },
        {
            "account_number": "VK2",
            "partner_number": "FEHLT",
            "account_category": "01",
            "payment_terms": "Z014",
            "currency": "EUR",
        },
    ],
}


@dataclass
class Assessed:
    owner: User
    dataset: Dataset
    snapshot: DatasetSnapshot
    run_id: uuid.UUID


@pytest.fixture
def assessed(db: Session, make_user: Callable[..., User]) -> Assessed:
    """Owner `owner` (admin role) with one assessed snapshot; VK2 breaks DQ-003."""
    owner = make_user(Role.ADMIN, "owner")
    sync_reference_data(db)
    dataset = Dataset(name="Testbestand Ä/1", owner_id=owner.id, is_synthetic=True)
    db.add(dataset)
    db.flush()
    snapshot = create_snapshot(db, dataset, kind=SnapshotKind.IMPORT, created_by=owner, new_records=RECORDS)
    db.commit()
    profile = db.scalars(
        select(MigrationProfile).where(MigrationProfile.code == "selected_master_data_transfer")
    ).one()
    run = request_assessment(
        db,
        owner,
        AssessmentCreate(snapshot_id=snapshot.id, profile_id=profile.id, as_of_date=date(2026, 1, 1)),
    )
    db.expire_all()
    stored = db.get(AssessmentRun, run.id)
    assert stored is not None
    assert stored.status == "completed", stored.error_message
    return Assessed(owner, dataset, snapshot, run.id)
