"""device rules accept devices in stock and one device in two installations

SAP creates a device at goods receipt, before it is installed, and assigns one device to two
installations when Marktlokation and Messlokation are kept apart. DQ-011 and DQ-019 reported both.
The new settings do not exist in older rule versions, so every installation gets a new version;
all other settings are taken over.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

NEW = {
    "DQ-011": (
        '{"ignore_same_location": true}',
        "Meldet Geräte, deren Kombination aus Serialnummer und Gerätetyp im selben Zeitraum mehrfach "
        "vorkommt, und Geräte, deren Geräteplatz zu einem anderen Anschlussobjekt gehört als ihre Anlage. "
        "Datensätze am selben Geräteplatz mit verschiedenen Anlagen gelten als ein Gerät, das mehreren "
        "Anlagen zugeordnet ist, und werden nicht gemeldet. Alle Teile sind einzeln einstellbar.",
    ),
    "DQ-019": (
        '{"allow_uninstalled_devices": true}',
        "Meldet leere oder nicht auflösbare Referenzen von Geräten, Zählpunkten und Zuordnungen, die keine "
        "andere Regel prüft. Geräte ohne Geräteplatz und ohne Anlage gelten als nicht eingebaut und werden "
        "nicht gemeldet; das ist einstellbar. Meldet außerdem isolierte Datensätze, auf die kein abhängiger "
        "Datensatz verweist, zum Beispiel Geschäftspartner ohne Vertragskonto. Welche Gruppen auf Isolation "
        "geprüft werden, ist konfigurierbar.",
    ),
}
OLD = {
    "DQ-011": "Meldet Geräte, deren Kombination aus Serialnummer und Gerätetyp im selben Zeitraum mehrfach "
    "vorkommt, und Geräte, deren Geräteplatz zu einem anderen Anschlussobjekt gehört als ihre Anlage. Beide "
    "Teile sind einzeln abschaltbar.",
    "DQ-019": "Meldet leere oder nicht auflösbare Referenzen von Geräten, Zählpunkten und Zuordnungen, die "
    "keine andere Regel prüft. Meldet außerdem isolierte Datensätze, auf die kein abhängiger Datensatz "
    "verweist, zum Beispiel Geschäftspartner ohne Vertragskonto. Welche Gruppen auf Isolation geprüft "
    "werden, ist konfigurierbar.",
}

SET_TEXT = "UPDATE quality_rules SET description_de = :description WHERE rule_code = :code"
ADD_VERSION = """
    WITH added AS (
        INSERT INTO rule_versions (id, rule_id, version, severity, configuration)
        SELECT gen_random_uuid(), r.id, v.version + 1, v.severity,
               v.configuration || CAST(:setting AS jsonb)
        FROM quality_rules r
        JOIN rule_versions v ON v.rule_id = r.id AND v.version = r.current_version
        WHERE r.rule_code = :code
        RETURNING rule_id, version
    )
    UPDATE quality_rules SET current_version = added.version FROM added WHERE id = added.rule_id
"""
# The old code refuses unknown settings, so a version without them becomes the current one.
DROP_VERSION = """
    INSERT INTO rule_versions (id, rule_id, version, severity, configuration)
    SELECT gen_random_uuid(), r.id, v.version + 1, v.severity,
           v.configuration - 'ignore_same_location' - 'allow_uninstalled_devices'
    FROM quality_rules r
    JOIN rule_versions v ON v.rule_id = r.id AND v.version = r.current_version
    WHERE r.rule_code IN ('DQ-011', 'DQ-019')
"""


def upgrade() -> None:
    for code, (setting, description) in NEW.items():
        op.execute(sa.text(SET_TEXT).bindparams(description=description, code=code))
        op.execute(sa.text(ADD_VERSION).bindparams(setting=setting, code=code))


def downgrade() -> None:
    op.execute(DROP_VERSION)
    op.execute(
        "UPDATE quality_rules SET current_version = current_version + 1 "
        "WHERE rule_code IN ('DQ-011', 'DQ-019')"
    )
    for code, description in OLD.items():
        op.execute(sa.text(SET_TEXT).bindparams(description=description, code=code))
