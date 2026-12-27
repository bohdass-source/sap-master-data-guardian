"""Import pipeline through the API against PostgreSQL."""

import csv
import io
import json
import threading
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import ConflictError
from app.demo.generator import generate_clean, generate_corrupted
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType, ImportSource, ImportStatus, Role
from app.domain.permissions import ROLE_PERMISSIONS, Permission
from app.integrations.mock_sap.client import MockSAPAdapter
from app.models import (
    AuditEvent,
    Dataset,
    DatasetAccess,
    DatasetSnapshot,
    ImportJob,
    SourceRecord,
    User,
)
from app.repositories import snapshots
from app.services import imports as service
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

URL = "/api/v1/imports"
DATA = Path(__file__).resolve().parents[3] / "data/synthetic/corrupted"
E = EntityType
SECRET = "Geheimnachname"

ClientFor = Callable[..., TestClient]

PARTNERS = (
    f"GP-Nummer;Partnertyp;Nachname;Vorname;Ort;Bemerkung\n0001;Person;{SECRET};Ada;Ort A;intern {SECRET}\n"
)
PREMISES = "premise_number;floor;changed_on\n01;EG;01.02.2024\n02;OG;2024-02-01\n"


def upload(
    client: TestClient, files: dict[str, str | bytes], *, status: int = 201, **data: Any
) -> dict[str, Any]:
    if "dataset_id" not in data:
        data.setdefault("dataset_name", "Testbestand")
    parts = [("files", (name, content, None)) for name, content in files.items()]
    response = client.post(URL, files=parts, data=data)
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.fixture
def importer_without_pii(monkeypatch: pytest.MonkeyPatch) -> None:
    """No role of today imports without seeing personal data. The check must hold if one is added."""
    limited = frozenset(Permission) - {Permission.PII_READ, Permission.DATASET_READ_ALL}
    monkeypatch.setitem(ROLE_PERMISSIONS, Role.SAP_CONSULTANT, limited)


def commit(client: TestClient, job: dict[str, Any], *, status: int = 200, **body: Any) -> dict[str, Any]:
    response = client.post(f"{URL}/{job['id']}/commit", json=body)
    assert response.status_code == status, response.text
    result: dict[str, Any] = response.json()
    return result


def count(db: Session, model: type[Any]) -> int:
    db.rollback()  # see what other sessions have committed
    return db.scalar(select(func.count()).select_from(model)) or 0


def actions(db: Session) -> list[str]:
    db.rollback()
    return list(
        db.scalars(select(AuditEvent.action).where(~AuditEvent.action.like("auth.%")).order_by(AuditEvent.id))
    )


@pytest.fixture
def steward(client_for: ClientFor) -> TestClient:
    return client_for(Role.DATA_STEWARD)


# --- upload and commit ----------------------------------------------------------------------------


def test_upload_and_commit_creates_the_first_version(steward: TestClient, db: Session) -> None:
    job = upload(steward, {"partner.csv": PARTNERS, "verbrauchsstellen.csv": PREMISES})
    assert job["status"] == "staged"
    assert job["source"] == "upload"
    assert [f["entity_type"] for f in job["files"]] == ["business_partners", "premises"]
    assert job["files"][0]["column_mapping"]["last_name"] == "Nachname"
    assert job["files"][0]["unmapped_columns"] == ["Bemerkung"]
    assert (job["row_count"], job["valid_count"], job["rejected_count"]) == (3, 3, 0)
    assert count(db, DatasetSnapshot) == 0

    done = commit(steward, job, label="Erste Lieferung")
    assert done["status"] == "committed"
    assert done["snapshot_version"] == 1
    assert done["finished_at"]

    db.rollback()
    snapshot = db.scalars(select(DatasetSnapshot)).one()
    assert snapshot.label == "Erste Lieferung"
    assert snapshot.record_counts["premises"] == 2
    view = snapshots.load_view(db, snapshot.id)
    assert view.all(E.PREMISE)[0]["premise_number"] == "01"
    assert view.all(E.PREMISE)[0]["changed_on"] == date(2024, 2, 1)
    assert view.all(E.BUSINESS_PARTNER)[0]["partner_type"] == "PERSON"
    assert not db.scalars(select(Dataset)).one().is_synthetic
    assert actions(db) == ["dataset.created", "import.staged", "import.committed"]


@pytest.mark.parametrize("form", ["csv", "xlsx", "json"])
def test_the_demo_files_are_imported_without_loss(steward: TestClient, db: Session, form: str) -> None:
    records, manifest = generate_corrupted()
    files: dict[str, str | bytes]
    if form == "csv":
        files = {p.name: p.read_bytes() for p in sorted(DATA.glob("*.csv"))}
    elif form == "xlsx":
        files = {"export.xlsx": (DATA / "stammdaten_corrupted.xlsx").read_bytes()}
    else:
        files = {"export.json": json.dumps({et.value: rows for et, rows in records.items()}, default=str)}
    job = upload(steward, files)
    assert job["status"] == "staged"
    assert len(job["files"]) == 13
    assert job["rejected_count"] == 0
    commit(steward, job)

    db.rollback()
    snapshot = db.scalars(select(DatasetSnapshot)).one()
    assert snapshot.record_counts == manifest["record_counts"]
    view = snapshots.load_view(db, snapshot.id)
    for entity_type, rows in records.items():
        expected = [{k: None if is_blank(v) else v for k, v in row.items()} for row in rows]
        assert [dict(r) for r in view.all(entity_type)] == expected


def test_the_next_import_carries_other_groups_over(steward: TestClient, db: Session) -> None:
    first = commit(steward, upload(steward, {"partner.csv": PARTNERS, "premises.csv": PREMISES}))
    changed = "premise_number;floor\n99;DG\n"
    second = commit(steward, upload(steward, {"premises.csv": changed}, dataset_id=first["dataset_id"]))
    assert second["snapshot_version"] == 2

    db.rollback()
    old, new = db.scalars(select(DatasetSnapshot).order_by(DatasetSnapshot.version)).all()
    assert new.parent_id == old.id
    old_view, new_view = snapshots.load_view(db, old.id), snapshots.load_view(db, new.id)
    assert [r["premise_number"] for r in old_view.all(E.PREMISE)] == ["01", "02"]
    assert [r["premise_number"] for r in new_view.all(E.PREMISE)] == ["99"]
    assert new_view.all(E.BUSINESS_PARTNER) == old_view.all(E.BUSINESS_PARTNER)


# --- rejected rows and file errors ----------------------------------------------------------------


def test_rejected_rows_need_confirmation_and_stay_out(steward: TestClient, db: Session) -> None:
    content = PREMISES + "03;EG;31.02.2024\n01;EG;\n;EG;\n04;EG\n"
    job = upload(steward, {"premises.csv": content})
    assert (job["status"], job["valid_count"], job["rejected_count"]) == ("staged", 2, 4)

    error = commit(steward, job, status=409)["error"]
    assert error["code"] == "rejected_rows"
    assert error["details"] == {"rejected_count": 4}
    assert count(db, DatasetSnapshot) == 0

    commit(steward, job, accept_rejected=True)
    db.rollback()
    assert db.scalars(select(DatasetSnapshot)).one().record_counts["premises"] == 2

    url = f"{URL}/{job['id']}/files/{job['files'][0]['id']}/rows"
    page = steward.get(url, params={"status": "rejected", "page_size": 3}).json()
    assert page["total"] == 4
    assert [i["row_number"] for i in page["items"]] == [4, 5, 6]
    assert [i["errors"][0]["code"] for i in page["items"]] == ["invalid_date", "duplicate_key", "key_missing"]
    assert page["items"][0]["normalized"] is None


@pytest.mark.parametrize(
    ("files", "codes"),
    [
        ({"premises.csv": "floor\nEG\n"}, [["key_column_missing"]]),
        ({"premises.csv": "premise_number;floor\n"}, [["empty"]]),
        ({"premises.csv": ""}, [["empty"]]),
        ({"daten.csv": "a;b\n1;2\n"}, [["entity_unknown"]]),
        ({"premises.csv": "premise_number;changed_on\n1;x\n"}, [["no_valid_rows"]]),
        ({"premises.json": "{"}, [["unreadable"]]),
        (
            {"premises.csv": PREMISES, "premises.json": '[{"premise_number": "7"}]'},
            [["duplicate_entity"]] * 2,
        ),
    ],
)
def test_file_errors_block_the_commit(
    steward: TestClient, db: Session, files: dict[str, str | bytes], codes: list[list[str]]
) -> None:
    job = upload(steward, files)
    assert job["status"] == "invalid"
    assert [[e["code"] for e in f["file_errors"]] for f in job["files"]] == codes
    assert commit(steward, job, status=409, accept_rejected=True)["error"]["code"] == "import_invalid"
    assert count(db, DatasetSnapshot) == 0


def test_cover_sheet_of_a_workbook_does_not_block(steward: TestClient, db: Session) -> None:
    from openpyxl import Workbook

    book = Workbook()
    cover = book.active
    assert cover is not None
    cover.title = "Hinweise"
    cover.append(["Stand", "Autor"])
    cover.append(["heute", "Demo"])
    sheet = book.create_sheet("Verbrauchsstellen")
    sheet.append(["Verbrauchsstellennummer"])
    sheet.append(["01"])
    buffer = io.BytesIO()
    book.save(buffer)

    job = upload(steward, {"x.xlsx": buffer.getvalue()})
    assert job["status"] == "staged"
    assert [e["code"] for e in job["files"][0]["file_errors"]] == ["sheet_ignored"]
    commit(steward, job)
    db.rollback()
    counts = db.scalars(select(DatasetSnapshot)).one().record_counts
    assert sum(counts.values()) == counts["premises"] == 1


def test_errors_csv_names_places_but_no_values(steward: TestClient) -> None:
    content = f"partner_number;last_name;changed_on\n1;{SECRET * 20};\n2;x;{SECRET}\n"
    job = upload(steward, {"=partner.csv": content}, entity_types="business_partners")
    response = steward.get(f"{URL}/{job['id']}/errors.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    text = response.content.decode("utf-8-sig")
    assert SECRET not in text
    rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
    assert [(r["Zeile"], r["Feld"], r["Fehlercode"]) for r in rows] == [
        ("", "", "no_valid_rows"),
        ("2", "last_name", "too_long"),
        ("3", "changed_on", "invalid_date"),
    ]
    assert {r["Datei"] for r in rows} == {"'=partner.csv"}


# --- mapping --------------------------------------------------------------------------------------


def test_mapping_change_validates_the_stored_rows_again(steward: TestClient, db: Session) -> None:
    job = upload(steward, {"liste.csv": "Nr;Etage;Datum\n01;EG;01.01.2024\n02;OG;xx\n"})
    assert job["status"] == "invalid"
    file = job["files"][0]
    url = f"{URL}/{job['id']}/files/{file['id']}/mapping"

    mapping = {"premise_number": "Nr", "floor": "Etage", "changed_on": "Datum"}
    response = steward.put(url, json={"entity_type": "premises", "column_mapping": mapping})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "staged"
    assert (body["valid_count"], body["rejected_count"]) == (1, 1)
    assert body["files"][0]["file_errors"] == []

    mapping["changed_on"] = None  # type: ignore[assignment]
    body = steward.put(url, json={"entity_type": "premises", "column_mapping": mapping}).json()
    assert (body["valid_count"], body["rejected_count"]) == (2, 0)
    assert body["files"][0]["unmapped_columns"] == ["Datum"]
    commit(steward, body)
    assert steward.put(url, json={"entity_type": "premises", "column_mapping": mapping}).status_code == 409
    assert actions(db).count("import.mapping_changed") == 2


@pytest.mark.parametrize(
    "mapping", [{"unknown": "Nr"}, {"premise_number": "missing"}, {"premise_number": "Nr", "floor": "Nr"}]
)
def test_invalid_mappings_are_refused(steward: TestClient, mapping: dict[str, str]) -> None:
    job = upload(steward, {"liste.csv": "Nr;Etage\n01;EG\n"})
    url = f"{URL}/{job['id']}/files/{job['files'][0]['id']}/mapping"
    assert steward.put(url, json={"entity_type": "premises", "column_mapping": mapping}).status_code == 422
    other = f"{URL}/{job['id']}/files/{uuid.uuid4()}/mapping"
    assert steward.put(other, json={"entity_type": "premises", "column_mapping": {}}).status_code == 404


def test_mapping_change_can_solve_a_conflict_between_files(steward: TestClient) -> None:
    job = upload(
        steward,
        {"a.csv": PREMISES, "b.csv": "nr;raum\n1;Keller\n"},
        entity_types=["premises", "premises"],
    )
    assert {e["code"] for f in job["files"] for e in f["file_errors"]} == {
        "key_column_missing",
        "duplicate_entity",
    }
    url = f"{URL}/{job['id']}/files/{job['files'][1]['id']}/mapping"
    mapping = {"device_location_number": "nr", "location_note": "raum"}
    body = steward.put(url, json={"entity_type": "device_locations", "column_mapping": mapping}).json()
    assert body["status"] == "staged"
    assert all(f["file_errors"] == [] for f in body["files"])


# --- closing an import ----------------------------------------------------------------------------


def test_an_import_is_committed_only_once(steward: TestClient, db: Session) -> None:
    job = upload(steward, {"premises.csv": PREMISES})
    commit(steward, job)
    assert commit(steward, job, status=409)["error"]["code"] == "import_closed"
    assert steward.post(f"{URL}/{job['id']}/discard").status_code == 409
    assert count(db, DatasetSnapshot) == 1


def test_discard_removes_the_staged_rows(steward: TestClient, db: Session) -> None:
    job = upload(steward, {"premises.csv": PREMISES})
    assert count(db, SourceRecord) == 2
    body = steward.post(f"{URL}/{job['id']}/discard").json()
    assert body["status"] == "discarded"
    assert body["files"][0]["source_columns"] == [], "a file without header line shows data here"
    assert count(db, SourceRecord) == 0
    commit(steward, job, status=409)
    assert actions(db)[-1] == "import.discarded"


def test_a_failure_during_commit_leaves_nothing_behind(
    steward: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = upload(steward, {"partner.csv": PARTNERS, "premises.csv": PREMISES})
    before = actions(db)

    # The second entity group fails on the unique key, after the first one was written.
    original = service._valid_records

    def with_duplicate(session: Session, entity_type: EntityType, file: Any) -> list[dict[str, Any]]:
        records = original(session, entity_type, file)
        return records * 2 if entity_type is E.PREMISE else records

    monkeypatch.setattr(service, "_valid_records", with_duplicate)
    with pytest.raises(Exception, match="uq_premises"):
        steward.post(f"{URL}/{job['id']}/commit", json={})

    assert count(db, DatasetSnapshot) == 0
    assert count(db, snapshots.ENTITY_MODELS[E.BUSINESS_PARTNER]) == 0
    assert actions(db) == before
    assert db.scalars(select(ImportJob)).one().status is ImportStatus.STAGED

    monkeypatch.undo()
    assert commit(steward, job)["snapshot_version"] == 1


def test_parallel_commits_get_one_winner_or_consecutive_versions(steward: TestClient, db: Session) -> None:
    first = upload(steward, {"premises.csv": PREMISES})
    second = upload(steward, {"partner.csv": PARTNERS}, dataset_id=first["dataset_id"])
    user_id = db.scalars(select(User.id)).one()
    results: list[int | str] = []

    def run(job_id: str) -> None:
        with session_scope() as session:
            job = session.get_one(ImportJob, uuid.UUID(job_id))
            try:
                snapshot = service.commit_import(session, session.get_one(User, user_id), job)
                results.append(snapshot.version)
            except ConflictError as exc:
                results.append(exc.code)

    threads = [threading.Thread(target=run, args=(j["id"],)) for j in (first, first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results, key=str) == [1, 2, "import_closed"]
    db.rollback()
    latest = snapshots.latest_snapshot(db, uuid.UUID(first["dataset_id"]))
    assert latest is not None
    assert latest.record_counts["premises"] == 2
    assert latest.record_counts["business_partners"] == 1


# --- request validation ---------------------------------------------------------------------------


def test_rejected_uploads_store_nothing(steward: TestClient, db: Session) -> None:
    upload(steward, {"a.exe": b"MZ"}, status=415)
    upload(steward, {"premises.csv": PREMISES, "b.csv": b"%PDF-1.7"}, status=415)
    upload(steward, {"premises.csv": PREMISES}, status=422, dataset_name="  ")
    upload(steward, {"premises.csv": PREMISES}, status=422, dataset_name="x" * 161)
    upload(steward, {"premises.csv": PREMISES}, status=422, entity_types=["premises", "auto"])
    upload(steward, {"premises.csv": PREMISES}, status=422, entity_types="tables")
    upload(steward, {f"{i}.csv": PREMISES for i in range(14)}, status=413)
    assert steward.post(URL, data={"dataset_name": "x"}).status_code == 422
    assert count(db, Dataset) == 0
    assert count(db, ImportJob) == 0
    assert actions(db) == []


def test_dataset_id_and_name_exclude_each_other(steward: TestClient) -> None:
    job = upload(steward, {"premises.csv": PREMISES})
    upload(steward, {"premises.csv": PREMISES}, status=422, dataset_id=job["dataset_id"], dataset_name="Neu")
    upload(steward, {"premises.csv": PREMISES}, status=404, dataset_id=str(uuid.uuid4()))


def test_file_size_limit(steward: TestClient) -> None:
    too_large = b"premise_number\n" + b"1" * (10 * 1024 * 1024)
    assert upload(steward, {"premises.csv": too_large}, status=413)["error"]["code"] == "payload_too_large"


# --- permissions and visibility -------------------------------------------------------------------


@pytest.mark.parametrize("role", [Role.REVIEWER, Role.AUDITOR])
def test_reading_roles_cannot_change_imports(
    client_for: ClientFor, steward: TestClient, db: Session, role: Role
) -> None:
    job = upload(steward, {"premises.csv": PREMISES})
    reader = client_for(role)
    user_id = db.scalars(select(User.id).where(User.username == role.value)).one()
    db.add(DatasetAccess(dataset_id=uuid.UUID(job["dataset_id"]), user_id=user_id))
    db.commit()

    base = f"{URL}/{job['id']}"
    file_url = f"{base}/files/{job['files'][0]['id']}"
    assert reader.get(base).status_code == 200
    assert reader.get(f"{file_url}/rows").status_code == 200
    assert reader.get(f"{URL}/sources").status_code == 200
    upload(reader, {"premises.csv": PREMISES}, status=403)
    commit(reader, job, status=403)
    assert reader.post(f"{base}/discard").status_code == 403
    assert (
        reader.post(f"{URL}/from-source", json={"source": "synthetic_clean", "dataset_name": "x"}).status_code
        == 403
    )
    mapping = {"entity_type": "premises", "column_mapping": {}}
    assert reader.put(f"{file_url}/mapping", json=mapping).status_code == 403


def test_imports_of_other_users_look_like_missing_ones(client_for: ClientFor, steward: TestClient) -> None:
    job = upload(steward, {"premises.csv": PREMISES})
    stranger = client_for(Role.DATA_STEWARD, "stranger")
    for job_id in (job["id"], str(uuid.uuid4())):
        base = f"{URL}/{job_id}"
        file_url = f"{base}/files/{job['files'][0]['id']}"
        mapping = {"entity_type": "premises", "column_mapping": {}}
        responses = [
            stranger.get(base),
            stranger.get(f"{file_url}/rows"),
            stranger.get(f"{base}/errors.csv"),
            stranger.put(f"{file_url}/mapping", json=mapping),
            stranger.post(f"{base}/commit", json={}),
            stranger.post(f"{base}/discard"),
        ]
        assert [r.status_code for r in responses] == [404] * len(responses)
        assert {r.json()["error"]["message"] for r in responses} == {"Der Import wurde nicht gefunden."}
    upload(stranger, {"premises.csv": PREMISES}, status=404, dataset_id=job["dataset_id"])
    assert stranger.get(URL).json()["total"] == 0
    assert stranger.get(URL, params={"dataset_id": job["dataset_id"]}).status_code == 404


def test_session_and_csrf_token_are_required(anonymous: TestClient, steward: TestClient) -> None:
    assert anonymous.get(URL).status_code == 401
    del steward.headers["X-CSRF-Token"]
    upload(steward, {"premises.csv": PREMISES}, status=403)


def test_personal_data_is_masked_without_the_permission(
    client_for: ClientFor, steward: TestClient, db: Session
) -> None:
    shifted = f"0002;Person;Ada;{SECRET}\n"
    job = upload(steward, {"partner.csv": PARTNERS + shifted})
    employee = client_for(Role.EMPLOYEE)
    user_id = db.scalars(select(User.id).where(User.role == Role.EMPLOYEE)).one()
    db.add(DatasetAccess(dataset_id=uuid.UUID(job["dataset_id"]), user_id=user_id))
    db.commit()

    url = f"{URL}/{job['id']}/files/{job['files'][0]['id']}/rows"
    clear = steward.get(url).json()["items"]
    assert clear[0]["raw"]["Nachname"] == clear[0]["normalized"]["last_name"] == SECRET

    response = employee.get(url)
    assert SECRET not in response.text, "mapped, unmapped and shifted columns are all masked"
    valid, rejected = response.json()["items"]
    assert valid["raw"]["GP-Nummer"] == "0001"
    assert valid["raw"]["Ort"] == "Ort A"
    assert valid["normalized"]["last_name"] == "G•••"
    assert rejected["errors"][0]["code"] == "column_count"
    assert rejected["raw"]["GP-Nummer"] == "0•••"


def test_audit_details_contain_no_master_data(steward: TestClient, db: Session) -> None:
    commit(steward, upload(steward, {f"{SECRET}_partner.csv": PARTNERS}))
    db.rollback()
    details = db.scalars(select(AuditEvent.details)).all()
    assert SECRET not in str(details)


# --- lists and other sources ----------------------------------------------------------------------


def test_list_with_filters_and_pages(steward: TestClient) -> None:
    first = upload(steward, {"premises.csv": PREMISES})
    second = upload(steward, {"premises.csv": PREMISES}, dataset_id=first["dataset_id"])
    third = upload(steward, {"premises.csv": PREMISES}, dataset_name="Anderer Bestand")
    commit(steward, first)

    page = steward.get(URL, params={"page_size": 2}).json()
    assert page["total"] == 3
    assert [j["id"] for j in page["items"]] == [third["id"], second["id"]]
    same = steward.get(URL, params={"dataset_id": first["dataset_id"]}).json()["items"]
    assert {j["id"] for j in same} == {first["id"], second["id"]}
    committed = steward.get(URL, params={"status": "committed"}).json()["items"]
    assert [j["id"] for j in committed] == [first["id"]]
    assert steward.get(f"{URL}/{first['id']}").json() == committed[0]


def test_import_from_the_synthetic_source(steward: TestClient, db: Session) -> None:
    sources = {s["source"]: s for s in steward.get(f"{URL}/sources").json()}
    assert sources["synthetic_clean"]["available"]
    assert sources["s4hana"]["reason"].startswith("Nicht konfiguriert")

    payload = {"source": "synthetic_clean", "dataset_name": "Demo"}
    response = steward.post(f"{URL}/from-source", json=payload)
    assert response.status_code == 201, response.text
    job = response.json()
    assert (job["source"], job["status"], job["rejected_count"]) == ("synthetic", "staged", 0)
    assert commit(steward, job)["snapshot_version"] == 1
    db.rollback()
    assert db.scalars(select(Dataset)).one().is_synthetic
    view = snapshots.load_view(db, db.scalars(select(DatasetSnapshot.id)).one())
    assert [dict(r) for r in view.all(E.DEVICE)] == generate_clean()[E.DEVICE]


def test_source_that_is_not_configured(steward: TestClient, db: Session) -> None:
    response = steward.post(f"{URL}/from-source", json={"source": "s4hana", "dataset_name": "x"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "source_not_available"
    assert count(db, Dataset) == 0


def test_interrupted_source_stores_nothing(make_user: Callable[..., User], db: Session) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/mock/master-data":
            return httpx.Response(200, json={"entities": ["premises", "contracts"]})
        if request.url.path.endswith("premises"):
            page = {"items": [{"premise_number": "1"}], "has_more": False, "total": 1}
            return httpx.Response(200, json=page)
        return httpx.Response(500)

    user = make_user(Role.ADMIN)
    adapter = MockSAPAdapter(Settings(), transport=httpx.MockTransport(handler), sleep=lambda _: None)
    target = service.Target(None, "Neu")
    with pytest.raises(Exception, match="antwortet nicht"):
        service.stage_from_adapter(db, user, target, ImportSource.MOCK_SAP, adapter)
    assert count(db, Dataset) == 0


def test_upload_marks_a_synthetic_data_set_as_not_synthetic(steward: TestClient, db: Session) -> None:
    payload = {"source": "synthetic_clean", "dataset_name": "Demo"}
    job = steward.post(f"{URL}/from-source", json=payload).json()
    commit(steward, job)
    commit(steward, upload(steward, {"premises.csv": PREMISES}, dataset_id=job["dataset_id"]))
    db.rollback()
    assert not db.scalars(select(Dataset)).one().is_synthetic


def _share(db: Session, job: dict[str, Any], role: Role) -> None:
    user_id = db.scalars(select(User.id).where(User.role == role)).one()
    db.add(DatasetAccess(dataset_id=uuid.UUID(job["dataset_id"]), user_id=user_id))
    db.commit()


@pytest.mark.usefixtures("importer_without_pii")
@pytest.mark.parametrize("column", ["Nachname", "Bemerkung"])
def test_a_changed_mapping_cannot_reveal_personal_data(
    client_for: ClientFor, steward: TestClient, db: Session, column: str
) -> None:
    job = upload(steward, {"partner.csv": PARTNERS})
    consultant = client_for(Role.SAP_CONSULTANT)
    _share(db, job, Role.SAP_CONSULTANT)
    url = f"{URL}/{job['id']}/files/{job['files'][0]['id']}"
    shown = consultant.get(f"{URL}/{job['id']}").json()["files"][0]["source_columns"]
    name = shown[5] if column == "Bemerkung" else column
    body = {"entity_type": "devices", "column_mapping": {"device_number": "GP-Nummer", "serial_number": name}}
    assert consultant.put(f"{url}/mapping", json=body).status_code == 403
    assert SECRET not in consultant.get(f"{url}/rows").text

    # A role that may read the data decides, and everybody else then sees the result of that decision.
    body["column_mapping"]["serial_number"] = "Vorname"
    assert steward.put(f"{url}/mapping", json=body).status_code == 200


@pytest.mark.usefixtures("importer_without_pii")
def test_consultants_can_map_unknown_columns_of_their_own_file(client_for: ClientFor) -> None:
    consultant = client_for(Role.SAP_CONSULTANT)
    job = upload(consultant, {"partner.csv": PARTNERS})
    file = job["files"][0]
    assert "Bemerkung" in file["source_columns"], "the person who uploaded the file knows its columns"
    url = f"{URL}/{job['id']}/files/{file['id']}/mapping"
    mapping = file["column_mapping"] | {"city": "Bemerkung"}
    assert consultant.put(
        url, json={"entity_type": "business_partners", "column_mapping": mapping}
    ).is_success
    mapping |= {"partner_number": "Nachname", "last_name": None}
    response = consultant.put(url, json={"entity_type": "business_partners", "column_mapping": mapping})
    assert response.status_code == 403


@pytest.mark.usefixtures("importer_without_pii")
def test_a_file_without_header_does_not_show_its_first_row(
    client_for: ClientFor, steward: TestClient, db: Session
) -> None:
    job = upload(steward, {"business_partners.csv": f"0001;{SECRET}\n0002;Zweitname\n"})
    consultant = client_for(Role.SAP_CONSULTANT)
    _share(db, job, Role.SAP_CONSULTANT)
    file_url = f"{URL}/{job['id']}/files/{job['files'][0]['id']}"
    for path in (URL, f"{URL}/{job['id']}", f"{file_url}/rows"):
        assert SECRET not in consultant.get(path).text
    hidden = consultant.get(f"{URL}/{job['id']}").json()["files"][0]["source_columns"]
    assert SECRET in steward.get(f"{URL}/{job['id']}").text

    # The neutral names can be sent back.
    body = {"entity_type": "business_partners", "column_mapping": {"last_name": hidden[1]}}
    response = consultant.put(f"{file_url}/mapping", json=body)
    assert response.status_code == 200, response.text
    assert SECRET not in response.text
    assert consultant.post(f"{URL}/{job['id']}/discard").is_success
    assert SECRET not in consultant.get(f"{URL}/{job['id']}").text


def test_an_empty_table_of_a_source_does_not_block_the_others(
    make_user: Callable[..., User], db: Session
) -> None:
    user = make_user(Role.DATA_STEWARD)
    dataset = Dataset(name="Quelle", owner_id=user.id, description="", is_synthetic=False)
    db.add(dataset)
    db.flush()
    premise = {"premise_number": "1", "floor": "EG"}

    def stage(records: dict[EntityType, list[dict[str, Any]]]) -> ImportJob:
        return service.stage_records(db, user, ImportSource.S4HANA, dataset, records)

    service.commit_import(db, user, stage({E.PREMISE: [premise], E.DEVICE: [{"device_number": "G1"}]}))
    job = stage({E.PREMISE: [premise, premise | {"premise_number": "2"}], E.DEVICE: []})
    assert [e["code"] for e in job.files[1].file_errors] == ["source_empty"]
    snapshot = service.commit_import(db, user, job)
    assert snapshot.record_counts["premises"] == 2
    assert snapshot.record_counts["devices"] == 1, "an empty delivery does not delete the known records"

    assert stage({E.PREMISE: [], E.DEVICE: []}).status is ImportStatus.INVALID


def test_a_value_in_the_wrong_column_stays_masked(
    client_for: ClientFor, steward: TestClient, db: Session
) -> None:
    header, *_ = PARTNERS.splitlines()
    swapped = f"{header};Geändert am\n0001;Person;Muster;Ada;Ort A;;{SECRET}\n"
    job = upload(steward, {"partner.csv": swapped})
    employee = client_for(Role.EMPLOYEE)
    user_id = db.scalars(select(User.id).where(User.role == Role.EMPLOYEE)).one()
    db.add(DatasetAccess(dataset_id=uuid.UUID(job["dataset_id"]), user_id=user_id))
    db.commit()
    response = employee.get(f"{URL}/{job['id']}/files/{job['files'][0]['id']}/rows")
    row = response.json()["items"][0]
    assert row["errors"][0]["field"] == "changed_on"
    assert SECRET not in response.text
    assert row["raw"]["GP-Nummer"] == "0001"
