"""Rules, built-in profiles and mappings that every installation needs."""

import uuid

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.migration.builtin_mappings import BUILTIN_MAPPINGS
from app.migration.builtin_profiles import BUILTIN_PROFILES
from app.models import MappingProfile, MigrationProfile, QualityRule, RuleVersion
from app.quality.registry import RULES


def sync_reference_data(session: Session) -> None:
    """Insert what is missing. Safe to repeat and to run in several processes at once.

    Existing rows stay as they are: severity, configuration and activation may have been changed
    by users. New rows are recognised by their code.
    """
    for code, rule in RULES.items():
        rule_id = session.scalar(
            insert(QualityRule)
            .values(
                id=uuid.uuid4(),
                rule_code=code,
                name_de=rule.name_de,
                description_de=rule.description_de,
                entity_types=[et.value for et in rule.entity_types],
                category=rule.category,
                remediation_guidance=rule.remediation_guidance,
                enabled=rule.enabled_by_default,
                current_version=1,
            )
            .on_conflict_do_nothing(index_elements=["rule_code"])
            .returning(QualityRule.id)
        )
        if rule_id is not None:
            session.add(
                RuleVersion(
                    rule_id=rule_id,
                    version=1,
                    severity=rule.severity,
                    configuration=dict(rule.default_config),
                )
            )
    for profile in BUILTIN_PROFILES:
        session.execute(
            insert(MigrationProfile)
            .values(id=uuid.uuid4(), is_builtin=True, **profile.model_dump(mode="json"))
            .on_conflict_do_nothing(index_elements=["code"])
        )
    for mapping in BUILTIN_MAPPINGS:
        session.execute(
            insert(MappingProfile)
            .values(id=uuid.uuid4(), **mapping)
            .on_conflict_do_nothing(index_elements=["code"])
        )
    session.commit()
