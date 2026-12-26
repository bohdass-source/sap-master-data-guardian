"""initial schema

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


# Snapshots are immutable and the audit trail is append-only. Both are enforced here, below the
# application, so that a bug in a service cannot rewrite history.
IMMUTABLE_TABLES = (
    "business_partners",
    "contract_accounts",
    "connection_objects",
    "premises",
    "installations",
    "contracts",
    "device_locations",
    "devices",
    "points_of_delivery",
    "market_locations",
    "metering_locations",
    "location_assignments",
    "pod_assignments",
)


def create_guards() -> None:
    op.execute(
        """
        CREATE FUNCTION guardian_reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% on % is not allowed: rows are immutable', TG_OP, TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation';
        END $$
        """
    )
    # Only source_record_id may change (ON DELETE SET NULL when staging data is purged).
    op.execute(
        """
        CREATE FUNCTION guardian_reject_master_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF to_jsonb(NEW) - 'source_record_id' IS DISTINCT FROM to_jsonb(OLD) - 'source_record_id' THEN
                RAISE EXCEPTION 'UPDATE on % is not allowed: snapshots are immutable', TG_TABLE_NAME
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END $$
        """
    )
    for table in IMMUTABLE_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION guardian_reject_master_update()"
        )
    for table in ("audit_events", "review_decisions"):
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION guardian_reject_change()"
        )


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_name", sa.String(length=120), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("object_type", sa.String(length=40), nullable=False),
        sa.Column("object_id", sa.String(length=60), nullable=True),
        sa.Column("dataset_id", sa.Uuid(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index(op.f("ix_audit_events_action"), "audit_events", ["action"], unique=False)
    op.create_index(
        "ix_audit_events_dataset_created", "audit_events", ["dataset_id", "created_at"], unique=False
    )
    op.create_index("ix_audit_events_object", "audit_events", ["object_type", "object_id"], unique=False)
    op.create_table(
        "mapping_profiles",
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("name_de", sa.String(length=160), nullable=False),
        sa.Column("description_de", sa.Text(), nullable=False),
        sa.Column("entries", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mapping_profiles")),
        sa.UniqueConstraint("code", name=op.f("uq_mapping_profiles_code")),
    )
    op.create_table(
        "migration_profiles",
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("name_de", sa.String(length=160), nullable=False),
        sa.Column("description_de", sa.Text(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_builtin", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_migration_profiles")),
        sa.UniqueConstraint("code", name=op.f("uq_migration_profiles_code")),
    )
    op.create_table(
        "quality_rules",
        sa.Column("rule_code", sa.String(length=10), nullable=False),
        sa.Column("name_de", sa.String(length=200), nullable=False),
        sa.Column("description_de", sa.Text(), nullable=False),
        sa.Column("entity_types", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "completeness",
                "uniqueness",
                "validity",
                "consistency",
                "referential_integrity",
                "timeliness",
                "migration_readiness",
                name="rulecategory",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("remediation_guidance", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quality_rules")),
        sa.UniqueConstraint("rule_code", name=op.f("uq_quality_rules_rule_code")),
    )
    op.create_table(
        "users",
        sa.Column("username", sa.String(length=80), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "admin",
                "sap_consultant",
                "data_steward",
                "reviewer",
                "auditor",
                name="role",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("failed_logins", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
    )
    op.create_table(
        "datasets",
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_datasets_owner_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_datasets")),
    )
    op.create_index(op.f("ix_datasets_owner_id"), "datasets", ["owner_id"], unique=False)
    op.create_table(
        "review_decisions",
        sa.Column("subject_type", sa.String(length=30), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=40), nullable=False),
        sa.Column("to_status", sa.String(length=40), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name=op.f("fk_review_decisions_decided_by")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_decisions")),
    )
    op.create_index(
        "ix_review_decisions_subject", "review_decisions", ["subject_type", "subject_id"], unique=False
    )
    op.create_table(
        "rule_versions",
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "severity",
            sa.Enum(
                "critical",
                "high",
                "medium",
                "low",
                name="severity",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_rule_versions_created_by")),
        sa.ForeignKeyConstraint(
            ["rule_id"], ["quality_rules.id"], name=op.f("fk_rule_versions_rule_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_versions")),
        sa.UniqueConstraint("rule_id", "version", name=op.f("uq_rule_versions_rule_id_version")),
    )
    op.create_table(
        "user_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_sessions_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_sessions_token_hash")),
    )
    op.create_index(op.f("ix_user_sessions_expires_at"), "user_sessions", ["expires_at"], unique=False)
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.create_table(
        "ai_generations",
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column(
            "provider",
            sa.Enum(
                "offline",
                "ollama",
                "openai",
                name="aiprovider",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_sha256", sa.String(length=64), nullable=False),
        sa.Column("masked_fields", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("fallback_reason", sa.String(length=200), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_ai_generations_dataset_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name=op.f("fk_ai_generations_requested_by")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_generations")),
    )
    op.create_index(op.f("ix_ai_generations_dataset_id"), "ai_generations", ["dataset_id"], unique=False)
    op.create_table(
        "dataset_access",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_dataset_access_dataset_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_dataset_access_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("dataset_id", "user_id", name=op.f("pk_dataset_access")),
    )
    op.create_index(op.f("ix_dataset_access_user_id"), "dataset_access", ["user_id"], unique=False)
    op.create_table(
        "dataset_snapshots",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "import",
                "corrected",
                name="snapshotkind",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("record_counts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_dataset_snapshots_created_by")),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_dataset_snapshots_dataset_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_dataset_snapshots_parent_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dataset_snapshots")),
        sa.UniqueConstraint("dataset_id", "version", name=op.f("uq_dataset_snapshots_dataset_id_version")),
    )
    op.create_table(
        "assessment_runs",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("profile_code", sa.String(length=60), nullable=False),
        sa.Column("profile_configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "queued",
                "running",
                "completed",
                "failed",
                name="runstatus",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("readiness", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("score", sa.Double(), nullable=True),
        sa.Column(
            "readiness_status",
            sa.Enum(
                "not_assessed",
                "assessment_in_progress",
                "requires_remediation",
                "ready_for_technical_review",
                name="readinessstatus",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=True,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_assessment_runs_dataset_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"], ["migration_profiles.id"], name=op.f("fk_assessment_runs_profile_id")
        ),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name=op.f("fk_assessment_runs_requested_by")),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_assessment_runs_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessment_runs")),
    )
    op.create_index(op.f("ix_assessment_runs_dataset_id"), "assessment_runs", ["dataset_id"], unique=False)
    op.create_index(op.f("ix_assessment_runs_snapshot_id"), "assessment_runs", ["snapshot_id"], unique=False)
    op.create_index(op.f("ix_assessment_runs_status"), "assessment_runs", ["status"], unique=False)
    op.create_table(
        "import_jobs",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=True),
        sa.Column(
            "source",
            sa.Enum(
                "upload",
                "synthetic",
                "mock_sap",
                "s4hana",
                name="importsource",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "staged",
                "invalid",
                "committed",
                "discarded",
                name="importstatus",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_import_jobs_created_by")),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_import_jobs_dataset_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_import_jobs_snapshot_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_jobs")),
    )
    op.create_index(op.f("ix_import_jobs_dataset_id"), "import_jobs", ["dataset_id"], unique=False)
    op.create_table(
        "duplicate_candidates",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column(
            "entity_type",
            sa.Enum(
                "business_partners",
                "contract_accounts",
                "connection_objects",
                "premises",
                "installations",
                "contracts",
                "device_locations",
                "devices",
                "points_of_delivery",
                "market_locations",
                "metering_locations",
                "location_assignments",
                "pod_assignments",
                name="entitytype",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("key_a", sa.String(length=40), nullable=False),
        sa.Column("key_b", sa.String(length=40), nullable=False),
        sa.Column("score", sa.Double(), nullable=False),
        sa.Column(
            "method",
            sa.Enum(
                "exact",
                "normalized",
                "fuzzy",
                "semantic",
                name="matchmethod",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("components", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("blocking_keys", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "new",
                "in_review",
                "confirmed_duplicate",
                "not_duplicate",
                "resolved",
                name="duplicatestatus",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            'key_a COLLATE "C" < key_b COLLATE "C"', name=op.f("ck_duplicate_candidates_ordered_pair")
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name=op.f("fk_duplicate_candidates_dataset_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["assessment_runs.id"],
            name=op.f("fk_duplicate_candidates_run_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_duplicate_candidates_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_duplicate_candidates")),
        sa.UniqueConstraint(
            "run_id",
            "entity_type",
            "key_a",
            "key_b",
            name=op.f("uq_duplicate_candidates_run_id_entity_type_key_a_key_b"),
        ),
    )
    op.create_index(
        op.f("ix_duplicate_candidates_dataset_id"), "duplicate_candidates", ["dataset_id"], unique=False
    )
    op.create_index(
        "ix_duplicate_candidates_run_status", "duplicate_candidates", ["run_id", "status"], unique=False
    )
    op.create_table(
        "import_files",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=10), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "entity_type",
            sa.Enum(
                "business_partners",
                "contract_accounts",
                "connection_objects",
                "premises",
                "installations",
                "contracts",
                "device_locations",
                "devices",
                "points_of_delivery",
                "market_locations",
                "metering_locations",
                "location_assignments",
                "pod_assignments",
                name="entitytype",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=True,
        ),
        sa.Column("source_columns", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("column_mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("file_errors", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("valid_count", sa.Integer(), nullable=False),
        sa.Column("rejected_count", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"], ["import_jobs.id"], name=op.f("fk_import_files_job_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_files")),
        sa.UniqueConstraint("job_id", "position", name=op.f("uq_import_files_job_id_position")),
    )
    op.create_table(
        "quality_issues",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("rule_version_id", sa.Uuid(), nullable=False),
        sa.Column("rule_code", sa.String(length=10), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "completeness",
                "uniqueness",
                "validity",
                "consistency",
                "referential_integrity",
                "timeliness",
                "migration_readiness",
                name="rulecategory",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "entity_type",
            sa.Enum(
                "business_partners",
                "contract_accounts",
                "connection_objects",
                "premises",
                "installations",
                "contracts",
                "device_locations",
                "devices",
                "points_of_delivery",
                "market_locations",
                "metering_locations",
                "location_assignments",
                "pod_assignments",
                name="entitytype",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("entity_id", sa.String(length=40), nullable=False),
        sa.Column("field", sa.String(length=60), nullable=True),
        sa.Column(
            "severity",
            sa.Enum(
                "critical",
                "high",
                "medium",
                "low",
                name="severity",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("blocking", sa.Boolean(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "in_review",
                "approved",
                "resolved",
                "rejected",
                "false_positive",
                "waived",
                name="issuestatus",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("proposed_action", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("assigned_to", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], name=op.f("fk_quality_issues_assigned_to")),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_quality_issues_dataset_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["rule_version_id"], ["rule_versions.id"], name=op.f("fk_quality_issues_rule_version_id")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["assessment_runs.id"], name=op.f("fk_quality_issues_run_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_quality_issues_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quality_issues")),
        sa.UniqueConstraint("run_id", "fingerprint", name=op.f("uq_quality_issues_run_id_fingerprint")),
    )
    op.create_index(op.f("ix_quality_issues_assigned_to"), "quality_issues", ["assigned_to"], unique=False)
    op.create_index(
        "ix_quality_issues_dataset_fingerprint", "quality_issues", ["dataset_id", "fingerprint"], unique=False
    )
    op.create_index("ix_quality_issues_run_rule", "quality_issues", ["run_id", "rule_code"], unique=False)
    op.create_index("ix_quality_issues_run_status", "quality_issues", ["run_id", "status"], unique=False)
    op.create_index(op.f("ix_quality_issues_snapshot_id"), "quality_issues", ["snapshot_id"], unique=False)
    op.create_table(
        "reports",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column(
            "report_type",
            sa.Enum(
                "data_quality_report",
                "issues_report",
                "mapping_report",
                "data_export",
                name="reporttype",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "report_format",
            sa.Enum(
                "csv",
                "xlsx",
                "json",
                "html",
                name="reportformat",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("filename", sa.String(length=200), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_reports_created_by")),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name=op.f("fk_reports_dataset_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["assessment_runs.id"], name=op.f("fk_reports_run_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["dataset_snapshots.id"], name=op.f("fk_reports_snapshot_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
    )
    op.create_index(op.f("ix_reports_dataset_id"), "reports", ["dataset_id"], unique=False)
    op.create_table(
        "correction_proposals",
        sa.Column("issue_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column(
            "entity_type",
            sa.Enum(
                "business_partners",
                "contract_accounts",
                "connection_objects",
                "premises",
                "installations",
                "contracts",
                "device_locations",
                "devices",
                "points_of_delivery",
                "market_locations",
                "metering_locations",
                "location_assignments",
                "pod_assignments",
                name="entitytype",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("entity_id", sa.String(length=40), nullable=False),
        sa.Column("field", sa.String(length=60), nullable=False),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "proposed",
                "approved",
                "rejected",
                "applied",
                name="proposalstatus",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("proposed_by", sa.Uuid(), nullable=False),
        sa.Column("applied_snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["applied_snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_correction_proposals_applied_snapshot_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name=op.f("fk_correction_proposals_dataset_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["issue_id"],
            ["quality_issues.id"],
            name=op.f("fk_correction_proposals_issue_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by"], ["users.id"], name=op.f("fk_correction_proposals_proposed_by")
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_correction_proposals_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_correction_proposals")),
    )
    op.create_index(
        op.f("ix_correction_proposals_dataset_id"), "correction_proposals", ["dataset_id"], unique=False
    )
    op.create_index(
        op.f("ix_correction_proposals_issue_id"), "correction_proposals", ["issue_id"], unique=False
    )
    op.create_table(
        "issue_comments",
        sa.Column("issue_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], name=op.f("fk_issue_comments_author_id")),
        sa.ForeignKeyConstraint(
            ["issue_id"], ["quality_issues.id"], name=op.f("fk_issue_comments_issue_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_issue_comments")),
    )
    op.create_index(op.f("ix_issue_comments_issue_id"), "issue_comments", ["issue_id"], unique=False)
    op.create_table(
        "source_records",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "valid", "rejected", name="rowstatus", native_enum=False, create_constraint=True, length=40
            ),
            nullable=False,
        ),
        sa.Column("errors", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["file_id"], ["import_files.id"], name=op.f("fk_source_records_file_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_records")),
    )
    op.create_index(
        "ix_source_records_file_status_row",
        "source_records",
        ["file_id", "status", "row_number"],
        unique=False,
    )
    op.create_table(
        "business_partners",
        sa.Column("partner_number", sa.String(length=40), nullable=False),
        sa.Column("partner_type", sa.String(length=20), nullable=True),
        sa.Column("organization_name", sa.String(length=160), nullable=True),
        sa.Column("first_name", sa.String(length=80), nullable=True),
        sa.Column("last_name", sa.String(length=80), nullable=True),
        sa.Column("email", sa.String(length=160), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("street", sa.String(length=120), nullable=True),
        sa.Column("house_number", sa.String(length=20), nullable=True),
        sa.Column("postal_code", sa.String(length=20), nullable=True),
        sa.Column("city", sa.String(length=80), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_business_partners_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_business_partners_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_partners")),
        sa.UniqueConstraint(
            "snapshot_id", "partner_number", name=op.f("uq_business_partners_snapshot_id_partner_number")
        ),
    )
    op.create_table(
        "connection_objects",
        sa.Column("connection_object_number", sa.String(length=40), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("street", sa.String(length=120), nullable=True),
        sa.Column("house_number", sa.String(length=20), nullable=True),
        sa.Column("postal_code", sa.String(length=20), nullable=True),
        sa.Column("city", sa.String(length=80), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_connection_objects_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_connection_objects_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connection_objects")),
        sa.UniqueConstraint(
            "snapshot_id",
            "connection_object_number",
            name=op.f("uq_connection_objects_snapshot_id_connection_object_number"),
        ),
    )
    op.create_table(
        "contract_accounts",
        sa.Column("account_number", sa.String(length=40), nullable=False),
        sa.Column("partner_number", sa.String(length=40), nullable=True),
        sa.Column("account_category", sa.String(length=20), nullable=True),
        sa.Column("payment_terms", sa.String(length=20), nullable=True),
        sa.Column("dunning_procedure", sa.String(length=20), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_contract_accounts_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_contract_accounts_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contract_accounts")),
        sa.UniqueConstraint(
            "snapshot_id", "account_number", name=op.f("uq_contract_accounts_snapshot_id_account_number")
        ),
    )
    op.create_index(
        op.f("ix_contract_accounts_partner_number"), "contract_accounts", ["partner_number"], unique=False
    )
    op.create_table(
        "contracts",
        sa.Column("contract_number", sa.String(length=40), nullable=False),
        sa.Column("account_number", sa.String(length=40), nullable=True),
        sa.Column("installation_number", sa.String(length=40), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("division", sa.String(length=20), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_contracts_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_contracts_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contracts")),
        sa.UniqueConstraint(
            "snapshot_id", "contract_number", name=op.f("uq_contracts_snapshot_id_contract_number")
        ),
    )
    op.create_index(op.f("ix_contracts_account_number"), "contracts", ["account_number"], unique=False)
    op.create_index(
        op.f("ix_contracts_installation_number"), "contracts", ["installation_number"], unique=False
    )
    op.create_table(
        "device_locations",
        sa.Column("device_location_number", sa.String(length=40), nullable=False),
        sa.Column("connection_object_number", sa.String(length=40), nullable=True),
        sa.Column("location_note", sa.String(length=120), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_device_locations_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_device_locations_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_locations")),
        sa.UniqueConstraint(
            "snapshot_id",
            "device_location_number",
            name=op.f("uq_device_locations_snapshot_id_device_location_number"),
        ),
    )
    op.create_index(
        op.f("ix_device_locations_connection_object_number"),
        "device_locations",
        ["connection_object_number"],
        unique=False,
    )
    op.create_table(
        "devices",
        sa.Column("device_number", sa.String(length=40), nullable=False),
        sa.Column("serial_number", sa.String(length=40), nullable=True),
        sa.Column("device_location_number", sa.String(length=40), nullable=True),
        sa.Column("installation_number", sa.String(length=40), nullable=True),
        sa.Column("device_type", sa.String(length=40), nullable=True),
        sa.Column("manufacturer", sa.String(length=80), nullable=True),
        sa.Column("register_count", sa.Integer(), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("division", sa.String(length=20), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["dataset_snapshots.id"], name=op.f("fk_devices_snapshot_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_devices_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        sa.UniqueConstraint(
            "snapshot_id", "device_number", name=op.f("uq_devices_snapshot_id_device_number")
        ),
    )
    op.create_index(
        op.f("ix_devices_device_location_number"), "devices", ["device_location_number"], unique=False
    )
    op.create_index(op.f("ix_devices_installation_number"), "devices", ["installation_number"], unique=False)
    op.create_table(
        "installations",
        sa.Column("installation_number", sa.String(length=40), nullable=False),
        sa.Column("premise_number", sa.String(length=40), nullable=True),
        sa.Column("installation_type", sa.String(length=20), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("division", sa.String(length=20), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_installations_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_installations_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_installations")),
        sa.UniqueConstraint(
            "snapshot_id",
            "installation_number",
            name=op.f("uq_installations_snapshot_id_installation_number"),
        ),
    )
    op.create_index(
        op.f("ix_installations_premise_number"), "installations", ["premise_number"], unique=False
    )
    op.create_table(
        "location_assignments",
        sa.Column("assignment_key", sa.String(length=40), nullable=False),
        sa.Column("malo_key", sa.String(length=40), nullable=True),
        sa.Column("melo_key", sa.String(length=40), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_location_assignments_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_location_assignments_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_location_assignments")),
        sa.UniqueConstraint(
            "snapshot_id", "assignment_key", name=op.f("uq_location_assignments_snapshot_id_assignment_key")
        ),
    )
    op.create_index(
        op.f("ix_location_assignments_malo_key"), "location_assignments", ["malo_key"], unique=False
    )
    op.create_index(
        op.f("ix_location_assignments_melo_key"), "location_assignments", ["melo_key"], unique=False
    )
    op.create_table(
        "market_locations",
        sa.Column("malo_key", sa.String(length=40), nullable=False),
        sa.Column("malo_id", sa.String(length=50), nullable=True),
        sa.Column("network_operator_code", sa.String(length=20), nullable=True),
        sa.Column("supplier_code", sa.String(length=20), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("division", sa.String(length=20), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_market_locations_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_market_locations_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_market_locations")),
        sa.UniqueConstraint("snapshot_id", "malo_key", name=op.f("uq_market_locations_snapshot_id_malo_key")),
    )
    op.create_index(op.f("ix_market_locations_malo_id"), "market_locations", ["malo_id"], unique=False)
    op.create_table(
        "metering_locations",
        sa.Column("melo_key", sa.String(length=40), nullable=False),
        sa.Column("melo_id", sa.String(length=50), nullable=True),
        sa.Column("metering_operator_code", sa.String(length=20), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("division", sa.String(length=20), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_metering_locations_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_metering_locations_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_metering_locations")),
        sa.UniqueConstraint(
            "snapshot_id", "melo_key", name=op.f("uq_metering_locations_snapshot_id_melo_key")
        ),
    )
    op.create_index(op.f("ix_metering_locations_melo_id"), "metering_locations", ["melo_id"], unique=False)
    op.create_table(
        "pod_assignments",
        sa.Column("assignment_key", sa.String(length=40), nullable=False),
        sa.Column("pod_key", sa.String(length=40), nullable=True),
        sa.Column("market_object_type", sa.String(length=20), nullable=True),
        sa.Column("market_object_key", sa.String(length=40), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_pod_assignments_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_pod_assignments_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pod_assignments")),
        sa.UniqueConstraint(
            "snapshot_id", "assignment_key", name=op.f("uq_pod_assignments_snapshot_id_assignment_key")
        ),
    )
    op.create_index(
        op.f("ix_pod_assignments_market_object_key"), "pod_assignments", ["market_object_key"], unique=False
    )
    op.create_index(op.f("ix_pod_assignments_pod_key"), "pod_assignments", ["pod_key"], unique=False)
    op.create_table(
        "points_of_delivery",
        sa.Column("pod_key", sa.String(length=40), nullable=False),
        sa.Column("external_id", sa.String(length=50), nullable=True),
        sa.Column("installation_number", sa.String(length=40), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("division", sa.String(length=20), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_points_of_delivery_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_points_of_delivery_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_points_of_delivery")),
        sa.UniqueConstraint("snapshot_id", "pod_key", name=op.f("uq_points_of_delivery_snapshot_id_pod_key")),
    )
    op.create_index(
        op.f("ix_points_of_delivery_installation_number"),
        "points_of_delivery",
        ["installation_number"],
        unique=False,
    )
    op.create_table(
        "premises",
        sa.Column("premise_number", sa.String(length=40), nullable=False),
        sa.Column("connection_object_number", sa.String(length=40), nullable=True),
        sa.Column("floor", sa.String(length=20), nullable=True),
        sa.Column("location_note", sa.String(length=120), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("source_record_id", sa.BigInteger(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("changed_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["dataset_snapshots.id"],
            name=op.f("fk_premises_snapshot_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["source_records.id"],
            name=op.f("fk_premises_source_record_id"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_premises")),
        sa.UniqueConstraint(
            "snapshot_id", "premise_number", name=op.f("uq_premises_snapshot_id_premise_number")
        ),
    )
    op.create_index(
        op.f("ix_premises_connection_object_number"), "premises", ["connection_object_number"], unique=False
    )

    for table in IMMUTABLE_TABLES:  # keeps ON DELETE SET NULL fast when staging rows are purged
        op.create_index(f"ix_{table}_source_record_id", table, ["source_record_id"])

    create_guards()


def downgrade() -> None:
    op.drop_index(op.f("ix_premises_connection_object_number"), table_name="premises")
    op.drop_table("premises")
    op.drop_index(op.f("ix_points_of_delivery_installation_number"), table_name="points_of_delivery")
    op.drop_table("points_of_delivery")
    op.drop_index(op.f("ix_pod_assignments_pod_key"), table_name="pod_assignments")
    op.drop_index(op.f("ix_pod_assignments_market_object_key"), table_name="pod_assignments")
    op.drop_table("pod_assignments")
    op.drop_index(op.f("ix_metering_locations_melo_id"), table_name="metering_locations")
    op.drop_table("metering_locations")
    op.drop_index(op.f("ix_market_locations_malo_id"), table_name="market_locations")
    op.drop_table("market_locations")
    op.drop_index(op.f("ix_location_assignments_melo_key"), table_name="location_assignments")
    op.drop_index(op.f("ix_location_assignments_malo_key"), table_name="location_assignments")
    op.drop_table("location_assignments")
    op.drop_index(op.f("ix_installations_premise_number"), table_name="installations")
    op.drop_table("installations")
    op.drop_index(op.f("ix_devices_installation_number"), table_name="devices")
    op.drop_index(op.f("ix_devices_device_location_number"), table_name="devices")
    op.drop_table("devices")
    op.drop_index(op.f("ix_device_locations_connection_object_number"), table_name="device_locations")
    op.drop_table("device_locations")
    op.drop_index(op.f("ix_contracts_installation_number"), table_name="contracts")
    op.drop_index(op.f("ix_contracts_account_number"), table_name="contracts")
    op.drop_table("contracts")
    op.drop_index(op.f("ix_contract_accounts_partner_number"), table_name="contract_accounts")
    op.drop_table("contract_accounts")
    op.drop_table("connection_objects")
    op.drop_table("business_partners")
    op.drop_index("ix_source_records_file_status_row", table_name="source_records")
    op.drop_table("source_records")
    op.drop_index(op.f("ix_issue_comments_issue_id"), table_name="issue_comments")
    op.drop_table("issue_comments")
    op.drop_index(op.f("ix_correction_proposals_issue_id"), table_name="correction_proposals")
    op.drop_index(op.f("ix_correction_proposals_dataset_id"), table_name="correction_proposals")
    op.drop_table("correction_proposals")
    op.drop_index(op.f("ix_reports_dataset_id"), table_name="reports")
    op.drop_table("reports")
    op.drop_index(op.f("ix_quality_issues_snapshot_id"), table_name="quality_issues")
    op.drop_index("ix_quality_issues_run_status", table_name="quality_issues")
    op.drop_index("ix_quality_issues_run_rule", table_name="quality_issues")
    op.drop_index("ix_quality_issues_dataset_fingerprint", table_name="quality_issues")
    op.drop_index(op.f("ix_quality_issues_assigned_to"), table_name="quality_issues")
    op.drop_table("quality_issues")
    op.drop_table("import_files")
    op.drop_index("ix_duplicate_candidates_run_status", table_name="duplicate_candidates")
    op.drop_index(op.f("ix_duplicate_candidates_dataset_id"), table_name="duplicate_candidates")
    op.drop_table("duplicate_candidates")
    op.drop_index(op.f("ix_import_jobs_dataset_id"), table_name="import_jobs")
    op.drop_table("import_jobs")
    op.drop_index(op.f("ix_assessment_runs_status"), table_name="assessment_runs")
    op.drop_index(op.f("ix_assessment_runs_snapshot_id"), table_name="assessment_runs")
    op.drop_index(op.f("ix_assessment_runs_dataset_id"), table_name="assessment_runs")
    op.drop_table("assessment_runs")
    op.drop_table("dataset_snapshots")
    op.drop_index(op.f("ix_dataset_access_user_id"), table_name="dataset_access")
    op.drop_table("dataset_access")
    op.drop_index(op.f("ix_ai_generations_dataset_id"), table_name="ai_generations")
    op.drop_table("ai_generations")
    op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
    op.drop_index(op.f("ix_user_sessions_expires_at"), table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_table("rule_versions")
    op.drop_index("ix_review_decisions_subject", table_name="review_decisions")
    op.drop_table("review_decisions")
    op.drop_index(op.f("ix_datasets_owner_id"), table_name="datasets")
    op.drop_table("datasets")
    op.drop_table("users")
    op.drop_table("quality_rules")
    op.drop_table("migration_profiles")
    op.drop_table("mapping_profiles")
    op.drop_index("ix_audit_events_object", table_name="audit_events")
    op.drop_index("ix_audit_events_dataset_created", table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_action"), table_name="audit_events")
    op.drop_table("audit_events")
    op.execute("DROP FUNCTION guardian_reject_master_update()")
    op.execute("DROP FUNCTION guardian_reject_change()")
