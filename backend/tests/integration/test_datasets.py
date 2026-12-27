import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from app import cli
from app.core.clock import utcnow
from app.core.db import get_engine
from app.domain.catalog import CATALOG
from app.domain.enums import EntityType, Role, RowStatus, RunStatus
from app.models import (
    ENTITY_MODELS,
    AuditEvent,
    Dataset,
    DatasetSnapshot,
    ImportFile,
    Report,
    ReviewDecision,
    SourceRecord,
    User,
    UserSession,
)
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from api_factories import (
    RECORDS,
    add_snapshot,
    make_dataset,
    make_duplicate,
    make_import,
    make_issue,
    make_report,
    make_run,
    share,
)
from conftest import ApiClient

DATASETS = "/api/v1/datasets"
ClientFor = Callable[..., ApiClient]


def _user(db: Session, name: str) -> User:
    return db.scalars(select(User).where(User.username == name)).one()


def test_catalog_describes_every_field(client_for: ClientFor) -> None:
    entities = client_for(Role.AUDITOR).get("/api/v1/catalog").json()
    assert [e["type"] for e in entities] == [e.value for e in EntityType]
    partner = entities[0]
    assert partner["label"] == "Geschäftspartner"
    by_name = {f["name"]: f for f in partner["fields"]}
    assert by_name["partner_number"]["is_key"] is True
    assert by_name["last_name"]["pii"] is True
    assert by_name["partner_type"]["enum_values"] == ["PERSON", "ORGANIZATION"]


def test_list_shows_the_latest_snapshot_and_its_latest_run(client_for: ClientFor, db: Session) -> None:
    client = client_for(Role.DATA_STEWARD)
    owner = _user(db, "data_steward")
    dataset, first = make_dataset(db, owner)
    make_run(db, first, score=70)
    second = add_snapshot(db, dataset, owner, first)
    make_run(db, second, score=75)
    latest = make_run(db, second, score=91.5)
    make_run(db, second, status=RunStatus.RUNNING)
    empty = Dataset(name="Leer", owner_id=owner.id)
    db.add(empty)
    db.commit()

    page = client.get(DATASETS).json()
    assert page["total"] == 2
    by_name = {d["name"]: d for d in page["items"]}
    assert by_name["Leer"]["latest_snapshot"] is None
    snapshot = by_name["Testdaten"]["latest_snapshot"]
    assert (snapshot["version"], snapshot["latest_run_id"], snapshot["latest_score"]) == (
        2,
        str(latest.id),
        91.5,
    )
    assert snapshot["readiness_status"] == "requires_remediation"
    assert snapshot["total_records"] == 6
    assert snapshot["record_counts"]["business_partners"] == 3

    detail = client.get(f"{DATASETS}/{dataset.id}").json()
    assert [(s["version"], s["latest_score"]) for s in detail["snapshots"]] == [(2, 91.5), (1, 70)]
    assert detail["can_share"] is True


def test_readiness_status_before_the_first_result(client_for: ClientFor, db: Session) -> None:
    client = client_for(Role.DATA_STEWARD)
    dataset, snapshot = make_dataset(db, _user(db, "data_steward"))

    def status() -> str:
        return str(client.get(f"{DATASETS}/{dataset.id}").json()["snapshots"][0]["readiness_status"])

    assert status() == "not_assessed"
    make_run(db, snapshot, status=RunStatus.FAILED)
    assert status() == "not_assessed"
    make_run(db, snapshot, status=RunStatus.QUEUED)
    assert status() == "assessment_in_progress"


def test_list_needs_a_constant_number_of_queries(client_for: ClientFor, db: Session) -> None:
    client = client_for(Role.DATA_STEWARD)
    owner = _user(db, "data_steward")
    statements: list[str] = []

    def count(*args: object) -> None:
        statements.append(str(args[2]))

    def measure() -> int:
        statements.clear()
        event.listen(get_engine(), "before_cursor_execute", count)
        try:
            assert client.get(DATASETS).status_code == 200
        finally:
            event.remove(get_engine(), "before_cursor_execute", count)
        return len(statements)

    make_run(db, make_dataset(db, owner)[1])
    one = measure()
    for i in range(5):
        make_run(db, make_dataset(db, owner, f"D{i}")[1])
    assert measure() == one


def test_search_and_paging(client_for: ClientFor, db: Session) -> None:
    client = client_for(Role.DATA_STEWARD)
    for name in ("Nord 100%", "Nord 100", "Süd"):
        make_dataset(db, _user(db, "data_steward"), name)

    def names(**params: object) -> list[str]:
        return [d["name"] for d in client.get(DATASETS, params=params).json()["items"]]

    assert names(search="nord") == ["Nord 100", "Nord 100%"]
    assert names(search="100%") == ["Nord 100%"], "% is no wildcard"
    assert names(search="\x00") != [], "NUL characters are ignored"
    assert names(page=2, page_size=2) == ["Nord 100%"]
    assert client.get(DATASETS, params={"page_size": 1000}).status_code == 422


def test_sharing(client_for: ClientFor, db: Session) -> None:
    owner, reviewer = client_for(Role.DATA_STEWARD), client_for(Role.REVIEWER)
    reviewer_id = _user(db, "reviewer").id
    dataset, _ = make_dataset(db, _user(db, "data_steward"))
    url = f"{DATASETS}/{dataset.id}"
    assert reviewer.get(url).status_code == 404

    body = {"user_ids": [str(reviewer_id), str(dataset.owner_id)]}
    detail = owner.put(f"{url}/access", json=body).json()
    assert [u["id"] for u in detail["shared_with"]] == [str(reviewer_id)]
    assert reviewer.get(url).json()["can_share"] is False
    denied = reviewer.put(f"{url}/access", json={"user_ids": []})
    assert denied.status_code == 403

    admin = client_for(Role.ADMIN)
    assert admin.put(f"{url}/access", json={"user_ids": []}).json()["shared_with"] == []
    assert reviewer.get(url).status_code == 404
    events = db.scalars(
        select(AuditEvent.details).where(AuditEvent.action == "dataset.shared").order_by(AuditEvent.id)
    ).all()
    assert events == [
        {"added": [str(reviewer_id)], "removed": []},
        {"added": [], "removed": [str(reviewer_id)]},
    ]


def test_sharing_with_unknown_or_inactive_users_is_refused(client_for: ClientFor, db: Session) -> None:
    owner = client_for(Role.DATA_STEWARD)
    client_for(Role.REVIEWER)
    inactive = _user(db, "reviewer")
    inactive.is_active = False
    dataset, _ = make_dataset(db, _user(db, "data_steward"))
    for user_id in (uuid.uuid4(), inactive.id):
        response = owner.put(f"{DATASETS}/{dataset.id}/access", json={"user_ids": [str(user_id)]})
        assert response.status_code == 422


def test_an_owner_who_became_auditor_cannot_share(client_for: ClientFor, db: Session) -> None:
    auditor, _ = client_for(Role.AUDITOR), client_for(Role.REVIEWER)
    dataset, _ = make_dataset(db, _user(db, "auditor"))
    url = f"{DATASETS}/{dataset.id}"
    assert auditor.get(url).json()["can_share"] is False
    response = auditor.put(f"{url}/access", json={"user_ids": [str(_user(db, "reviewer").id)]})
    assert response.status_code == 403


def test_soft_delete_hides_the_dataset(client_for: ClientFor, db: Session) -> None:
    admin = client_for(Role.ADMIN)
    dataset, snapshot = make_dataset(db, _user(db, "admin"))
    issue = make_issue(db, make_run(db, snapshot))
    assert admin.delete(f"{DATASETS}/{dataset.id}").status_code == 204
    for url in (f"{DATASETS}/{dataset.id}", f"/api/v1/quality/issues/{issue.id}"):
        assert admin.get(url).status_code == 404
    assert admin.get(DATASETS).json()["total"] == 0
    assert db.scalar(select(func.count()).select_from(DatasetSnapshot)) == 1, "the data is still there"


class TestRecords:
    @pytest.fixture
    def url(self, client_for: ClientFor, db: Session) -> str:
        client_for(Role.DATA_STEWARD)
        client_for(Role.EMPLOYEE)
        dataset, snapshot = make_dataset(db, _user(db, "data_steward"))
        share(db, dataset, _user(db, "employee"))
        return f"{DATASETS}/{dataset.id}/snapshots/{snapshot.id}/records"

    @pytest.fixture
    def steward(self, url: str, anonymous: ApiClient) -> ApiClient:
        return anonymous.login("data_steward")

    def test_personal_data_is_masked_by_default(self, url: str, steward: ApiClient, db: Session) -> None:
        page = steward.get(url, params={"entity_type": "business_partners"}).json()
        assert [r["partner_number"] for r in page["items"]] == ["BP-1", "BP-2", "BP-3"]
        first = page["items"][0]
        assert (first["last_name"], first["email"], first["street"]) == ("M•••", "e•••", "H•••")
        assert (first["city"], first["changed_on"]) == ("Hamburg", "2025-05-01")
        assert set(page["masked_fields"]) == {
            "organization_name",
            "first_name",
            "last_name",
            "street",
            "house_number",
            "email",
            "phone",
        }
        assert db.scalars(select(AuditEvent).where(AuditEvent.action == "records.unmasked")).all() == []

    def test_unmasking_is_audited_with_counts_only(self, url: str, steward: ApiClient, db: Session) -> None:
        page = steward.get(url, params={"entity_type": "business_partners", "unmask": True}).json()
        assert page["items"][0]["last_name"] == "Musterfrau"
        assert page["masked_fields"] == []
        events = db.scalars(select(AuditEvent).where(AuditEvent.action == "records.unmasked")).all()
        assert [e.details for e in events] == [{"entity_type": "business_partners", "records": 3}]
        assert events[0].actor_name == "Data Steward"

    def test_unmasking_needs_the_permission(self, url: str, anonymous: ApiClient) -> None:
        employee = anonymous.login("employee")
        assert employee.get(url, params={"entity_type": "business_partners"}).status_code == 200
        response = employee.get(url, params={"entity_type": "business_partners", "unmask": True})
        assert response.status_code == 403
        assert "Musterfrau" not in response.text

    @pytest.mark.parametrize(
        ("search", "found"),
        [
            ("bp-2", ["BP-2"]),
            ("hamb", ["BP-1", "BP-2"]),
            ("Musterfrau", []),
            ("Kaffee", []),
            ("_", []),
            ("2025-05", ["BP-1"]),
        ],
    )
    def test_search_ignores_personal_columns(
        self, url: str, steward: ApiClient, search: str, found: list[str]
    ) -> None:
        for unmask in (False, True):
            params = {"entity_type": "business_partners", "search": search, "unmask": unmask}
            page = steward.get(url, params=params).json()
            assert ([r["partner_number"] for r in page["items"]], page["total"]) == (found, len(found))

    def test_paging_and_other_entities(self, url: str, steward: ApiClient) -> None:
        params = {"entity_type": "business_partners", "page": 2, "page_size": 2}
        page = steward.get(url, params=params).json()
        assert ([r["partner_number"] for r in page["items"]], page["total"]) == (["BP-3"], 3)
        assert steward.get(url, params={"entity_type": "contracts"}).json()["items"] == []
        assert steward.get(url, params={"entity_type": "users"}).status_code == 422

    def test_snapshot_must_belong_to_the_dataset(self, url: str, steward: ApiClient, db: Session) -> None:
        other, _ = make_dataset(db, _user(db, "data_steward"), "Andere")
        wrong = f"{DATASETS}/{other.id}/snapshots/{url.split('/')[-2]}/records"
        assert steward.get(wrong, params={"entity_type": "business_partners"}).status_code == 404


def test_every_entity_can_be_browsed(client_for: ClientFor, db: Session) -> None:
    client = client_for(Role.DATA_STEWARD)
    records = {t: RECORDS.get(t, []) for t in EntityType}
    dataset, snapshot = make_dataset(db, _user(db, "data_steward"), records=records)
    for entity_type in EntityType:
        response = client.get(
            f"{DATASETS}/{dataset.id}/snapshots/{snapshot.id}/records",
            params={"entity_type": entity_type.value, "search": "1"},
        )
        assert response.status_code == 200, entity_type


def _staging_rows(db: Session, dataset: Dataset, owner: User) -> None:
    job = make_import(db, dataset, owner)
    file = ImportFile(
        job_id=job.id, position=0, filename="a.csv", file_format="csv", size_bytes=1, sha256="0" * 64
    )
    db.add(file)
    db.flush()
    row = SourceRecord(file_id=file.id, row_number=1, raw={"a": "b"}, status=RowStatus.VALID)
    db.add(row)
    db.flush()
    snapshot = db.scalars(select(DatasetSnapshot).where(DatasetSnapshot.dataset_id == dataset.id)).one()
    model = ENTITY_MODELS[EntityType.DEVICE]
    key = CATALOG[EntityType.DEVICE].key
    db.add(model(**{"snapshot_id": snapshot.id, key: "GE-9", "source_record_id": row.id}))
    db.commit()


def test_purge_removes_old_data_and_keeps_the_audit_trail(
    db: Session, make_user: Callable[..., User], capsys: pytest.CaptureFixture[str]
) -> None:
    owner = make_user(Role.ADMIN)
    old, recent, active = (make_dataset(db, owner, n)[0] for n in ("alt", "neu", "aktiv"))
    runs = {s.dataset_id: make_run(db, s) for s in db.scalars(select(DatasetSnapshot)).all()}
    issue = make_issue(db, runs[old.id])
    make_duplicate(db, runs[old.id])
    make_report(db, runs[old.id], owner)
    _staging_rows(db, old, owner)
    db.add(
        ReviewDecision(
            subject_type="issue",
            subject_id=issue.id,
            from_status="open",
            to_status="in_review",
            decided_by=owner.id,
        )
    )
    outdated = make_report(db, runs[active.id], owner, created_at=utcnow() - timedelta(days=91))
    kept = make_report(db, runs[active.id], owner)
    old.deleted_at = utcnow() - timedelta(days=31)
    recent.deleted_at = utcnow() - timedelta(days=5)
    for days in (-1, 1):
        expires = utcnow() + timedelta(days=days)
        db.add(UserSession(user_id=owner.id, token_hash=str(days), expires_at=expires))
    db.commit()
    old_id, outdated_id, kept_id = old.id, outdated.id, kept.id

    assert cli.main(["purge", "--older-than-days", "30"]) == 0
    output = capsys.readouterr().out
    assert "Dry run" in output
    assert "data sets: 1, reports: 1, expired sessions: 1" in output
    db.expire_all()
    assert len(db.scalars(select(Dataset)).all()) == 3
    assert db.scalars(select(AuditEvent)).all() == []

    assert cli.main(["purge", "--older-than-days", "30", "--yes"]) == 0
    assert "Permanently removed" in capsys.readouterr().out
    db.expire_all()
    assert set(db.scalars(select(Dataset.name))) == {"neu", "aktiv"}
    assert db.scalars(select(Report.id)).all() == [kept_id]
    assert db.scalars(select(UserSession.token_hash)).all() == ["1"]
    assert db.scalar(select(func.count()).select_from(SourceRecord)) == 0
    assert db.scalar(select(func.count()).select_from(ReviewDecision)) == 1
    events = db.execute(select(AuditEvent.action, AuditEvent.object_id).order_by(AuditEvent.id)).all()
    assert [tuple(e) for e in events] == [
        ("dataset.purged", str(old_id)),
        ("report.deleted", str(outdated_id)),
    ]

    assert cli.main(["purge", "--older-than-days", "30", "--yes"]) == 0
    assert "data sets: 0, reports: 0, expired sessions: 0" in capsys.readouterr().out
