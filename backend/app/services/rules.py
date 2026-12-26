"""Quality rules: severity and configuration are versioned, the checks themselves are code."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationFailedError
from app.models import QualityRule, RuleVersion, User
from app.quality.registry import RULES, validate_config
from app.schemas.profiles import RuleOut, RuleUpdate, RuleVersionOut
from app.services import audit


def _out(rule: QualityRule, version: RuleVersion) -> RuleOut:
    definition = RULES.get(rule.rule_code)
    return RuleOut(
        id=rule.id,
        rule_code=rule.rule_code,
        name_de=rule.name_de,
        description_de=rule.description_de,
        entity_types=rule.entity_types,
        category=rule.category,
        severity=version.severity,
        enabled=rule.enabled,
        configuration=version.configuration,
        default_configuration=dict(definition.default_config) if definition else {},
        rule_version=version.version,
        remediation_guidance=rule.remediation_guidance,
    )


def list_rules(session: Session) -> list[RuleOut]:
    rows = session.execute(
        select(QualityRule, RuleVersion)
        .join(
            RuleVersion,
            (RuleVersion.rule_id == QualityRule.id) & (RuleVersion.version == QualityRule.current_version),
        )
        .order_by(QualityRule.rule_code)
    )
    return [_out(rule, version) for rule, version in rows]


def _get_rule(session: Session, rule_code: str, *, lock: bool = False) -> QualityRule:
    query = select(QualityRule).where(QualityRule.rule_code == rule_code)
    if lock:
        query = query.with_for_update()
    rule = session.scalar(query)
    if rule is None:
        raise NotFoundError("Die Regel wurde nicht gefunden.")
    return rule


def list_versions(session: Session, rule_code: str) -> list[RuleVersionOut]:
    rule = _get_rule(session, rule_code)
    versions = session.scalars(
        select(RuleVersion).where(RuleVersion.rule_id == rule.id).order_by(RuleVersion.version.desc())
    )
    return [RuleVersionOut.model_validate(v) for v in versions]


def update_rule(session: Session, user: User, rule_code: str, payload: RuleUpdate) -> RuleOut:
    rule = _get_rule(session, rule_code, lock=True)
    current = session.scalars(
        select(RuleVersion).where(RuleVersion.rule_id == rule.id, RuleVersion.version == rule.current_version)
    ).one()

    severity = payload.severity or current.severity
    configuration = current.configuration
    if payload.configuration is not None:
        try:
            configuration = validate_config(rule_code, payload.configuration)
        except ValueError as exc:
            raise ValidationFailedError(f"Die Konfiguration der Regel ist ungültig: {exc}.") from exc

    changed: list[str] = []
    if payload.enabled is not None and payload.enabled != rule.enabled:
        rule.enabled = payload.enabled
        changed.append("enabled")
    if severity != current.severity:
        changed.append("severity")
    if configuration != current.configuration:
        changed.append("configuration")
    if {"severity", "configuration"} & set(changed):
        # Issues point to the version they were found with, so history keeps its meaning.
        current = RuleVersion(
            rule_id=rule.id,
            version=rule.current_version + 1,
            severity=severity,
            configuration=configuration,
            created_by=user.id,
        )
        session.add(current)
        rule.current_version = current.version
    if changed:
        audit.record(
            session,
            user,
            "rule.updated",
            "rule",
            rule.rule_code,
            changed=changed,
            rule_version=rule.current_version,
            severity=severity.value,
            enabled=rule.enabled,
        )
    session.commit()
    return _out(rule, current)
