"""DQ-013 reports a repeated MaLo-ID also in separate periods

A MaLo-ID is assigned once and permanently (BDEW guide 1.0, chapters 3.1 and 3.2). Installations
that never changed the rule get a new rule version; settings made by a person stay as they are.
Findings keep pointing to the version that produced them.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

DESCRIPTION = (
    "Meldet Marktlokationen, deren formal gültige Marktlokations-ID bei mehreren Datensätzen vorkommt. "
    "Eine ID wird nur einmal und dauerhaft vergeben, deshalb zählen auch getrennte Zeiträume. Führt der "
    "Bestand Zeitscheiben derselben Marktlokation als eigene Datensätze, lässt sich die Prüfung auf "
    "überlappende Gültigkeit beschränken. Der Datensatz mit dem kleinsten Schlüssel wird nicht gemeldet; "
    "das ist keine Aussage darüber, welcher Datensatz richtig ist."
)
GUIDANCE = "Richtige Zuordnung der ID mit dem Netzbetreiber klären und die übrigen Datensätze berichtigen."
OLD_DESCRIPTION = (
    "Meldet Marktlokationen, deren formal gültige Marktlokations-ID bei mehreren Datensätzen vorkommt. "
    "Standardmäßig zählen nur Datensätze mit überlappender Gültigkeit. Der Datensatz mit dem kleinsten "
    "Schlüssel wird nicht gemeldet; das ist keine Aussage darüber, welcher Datensatz richtig ist."
)
OLD_GUIDANCE = (
    "Richtige Zuordnung der ID mit dem Netzbetreiber klären und die übrigen Datensätze berichtigen oder "
    "zeitlich abgrenzen."
)


def _set_texts(description: str, guidance: str) -> None:
    op.execute(
        sa.text(
            "UPDATE quality_rules SET description_de = :description, remediation_guidance = :guidance "
            "WHERE rule_code = 'DQ-013'"
        ).bindparams(description=description, guidance=guidance)
    )


def upgrade() -> None:
    _set_texts(DESCRIPTION, GUIDANCE)
    op.execute(
        """
        WITH added AS (
            INSERT INTO rule_versions (id, rule_id, version, severity, configuration)
            SELECT gen_random_uuid(), r.id, 2, v.severity,
                   v.configuration || '{"only_overlapping_validity": false}'::jsonb
            FROM quality_rules r
            JOIN rule_versions v ON v.rule_id = r.id AND v.version = 1
            WHERE r.rule_code = 'DQ-013' AND r.current_version = 1
            RETURNING rule_id
        )
        UPDATE quality_rules SET current_version = 2 WHERE id IN (SELECT rule_id FROM added)
        """
    )


def downgrade() -> None:
    # The added rule version stays: findings may point to it, and the old code can read it.
    _set_texts(OLD_DESCRIPTION, OLD_GUIDANCE)
