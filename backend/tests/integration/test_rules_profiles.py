import uuid
from collections.abc import Callable

import pytest
from app import cli
from app.domain.enums import Role, Severity
from app.models import AuditEvent, RuleVersion
from sqlalchemy import select
from sqlalchemy.orm import Session

from api_factories import make_profile, seed_rule
from conftest import ApiClient

RULE = "/api/v1/rules/DQ-013"
CONFIG = {"scope": "dataset", "only_overlapping_validity": False}
PROFILES = "/api/v1/profiles"
ClientFor = Callable[..., ApiClient]


@pytest.fixture
def admin(client_for: ClientFor, db: Session) -> ApiClient:
    seed_rule(db, "DQ-013", Severity.HIGH, configuration=CONFIG)
    seed_rule(db, "DQ-002")
    return client_for(Role.ADMIN)


def test_rules_are_listed_with_defaults(admin: ApiClient) -> None:
    rules = admin.get("/api/v1/rules").json()
    assert [r["rule_code"] for r in rules] == ["DQ-002", "DQ-013"]
    assert rules[1]["severity"] == "high"
    assert rules[1]["configuration"] == CONFIG
    assert rules[1]["default_configuration"] == CONFIG
    assert rules[1]["rule_version"] == 1


def test_severity_and_configuration_changes_create_versions(admin: ApiClient, db: Session) -> None:
    changed = admin.patch(RULE, json={"severity": "critical"}).json()
    assert (changed["severity"], changed["rule_version"]) == ("critical", 2)
    changed = admin.patch(RULE, json={"configuration": {"scope": "division"}}).json()
    assert (changed["severity"], changed["rule_version"]) == ("critical", 3)
    assert changed["configuration"] == CONFIG | {"scope": "division"}, "defaults are filled in"

    versions = admin.get(f"{RULE}/versions").json()
    assert [(v["version"], v["severity"]) for v in versions] == [
        (3, "critical"),
        (2, "critical"),
        (1, "high"),
    ]
    authors = db.scalars(select(RuleVersion.created_by).order_by(RuleVersion.version)).all()
    assert sum(a is not None for a in authors) == 2
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "rule.updated")).all()
    assert [(e.object_id, e.details["changed"]) for e in events] == [
        ("DQ-013", ["severity"]),
        ("DQ-013", ["configuration"]),
    ]


def test_switching_off_or_changing_nothing_adds_no_version(admin: ApiClient, db: Session) -> None:
    assert admin.patch(RULE, json={"enabled": False}).json()["enabled"] is False
    same = {"enabled": False, "severity": "high", "configuration": CONFIG}
    assert admin.patch(RULE, json=same).json()["rule_version"] == 1
    assert len(db.scalars(select(AuditEvent).where(AuditEvent.action == "rule.updated")).all()) == 1


def test_invalid_configuration_is_refused(admin: ApiClient) -> None:
    response = admin.patch(RULE, json={"configuration": {"unknown": 1}, "enabled": False})
    assert response.status_code == 422
    assert "unknown: unbekannter Schlüssel" in response.json()["error"]["message"]
    rule = next(r for r in admin.get("/api/v1/rules").json() if r["rule_code"] == "DQ-013")
    assert (rule["rule_version"], rule["enabled"]) == (1, True), "nothing is saved"


def test_unknown_rule(admin: ApiClient) -> None:
    assert admin.patch("/api/v1/rules/DQ-999", json={}).status_code == 404
    assert admin.get("/api/v1/rules/DQ-999/versions").status_code == 404


def test_create_profile(admin: ApiClient) -> None:
    body = {
        "code": "nur_strom",
        "name_de": "Nur Strom",
        "configuration": {"blocking_rules": ["DQ-013"], "rule_thresholds": {"DQ-002": {"max_findings": 3}}},
    }
    created = admin.post(PROFILES, json=body)
    assert created.status_code == 201
    assert created.json()["is_builtin"] is False
    assert created.json()["configuration"]["weights"]["referential_integrity"] == 30
    assert admin.post(PROFILES, json=body).json()["error"]["code"] == "profile_code_taken"
    assert [p["code"] for p in admin.get(PROFILES).json()] == ["nur_strom"]


@pytest.mark.parametrize(
    "configuration",
    [
        {"blocking_rules": ["DQ-777"]},
        {"warning_rules": ["DQ-777"]},
        {"rule_thresholds": {"DQ-777": {"max_findings": 1}}},
    ],
)
def test_profiles_must_reference_existing_rules(
    admin: ApiClient, db: Session, configuration: dict[str, object]
) -> None:
    body = {"code": "kaputt", "name_de": "K", "configuration": configuration}
    response = admin.post(PROFILES, json=body)
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {"unknown_rules": ["DQ-777"]}
    profile = make_profile(db)
    assert admin.patch(f"{PROFILES}/{profile.id}", json={"configuration": configuration}).status_code == 422


def test_builtin_profile_can_be_edited_but_keeps_its_code(admin: ApiClient, db: Session) -> None:
    profile = make_profile(db, "builtin", builtin=True)
    url = f"{PROFILES}/{profile.id}"
    changed = admin.patch(url, json={"configuration": {"minimum_score": 80}, "name_de": "Neu"}).json()
    assert (changed["code"], changed["name_de"], changed["configuration"]["minimum_score"]) == (
        "builtin",
        "Neu",
        80,
    )
    assert changed["updated_at"] is not None
    assert admin.patch(url, json={"code": "anders"}).status_code == 422
    assert admin.patch(f"{PROFILES}/{uuid.uuid4()}", json={}).status_code == 404

    unchanged = admin.patch(url, json={"name_de": "Neu"}).json()
    assert unchanged["updated_at"] == changed["updated_at"]
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "profile.updated")).all()
    assert [e.details for e in events] == [{"code": "builtin", "changed": ["name_de", "configuration"]}]


def test_cli_seeds_reference_data_and_keeps_user_changes(
    client_for: ClientFor, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["seed-reference"]) == 0
    client = client_for(Role.ADMIN)
    assert len(client.get("/api/v1/rules").json()) == 21
    assert all(p["is_builtin"] for p in client.get(PROFILES).json())
    client.patch(RULE, json={"severity": "low"})
    assert cli.main(["seed-reference"]) == 0
    rule = next(r for r in client.get("/api/v1/rules").json() if r["rule_code"] == "DQ-013")
    assert (rule["severity"], rule["rule_version"]) == ("low", 2)
    assert "up to date" in capsys.readouterr().out
