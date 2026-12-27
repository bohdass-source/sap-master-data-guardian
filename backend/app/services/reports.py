"""Generate, store and deliver reports."""

import hashlib
import io
import re
import uuid
import zipfile
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.domain.enums import EntityType, ReportFormat, ReportType, RunStatus
from app.domain.permissions import Permission, has_permission
from app.models import (
    AssessmentRun,
    Dataset,
    DatasetSnapshot,
    DuplicateCandidate,
    MappingProfile,
    QualityIssue,
    Report,
    User,
)
from app.repositories import access
from app.schemas.common import Page
from app.schemas.reports import EXPORT_NOTICE, ReportOut, ReportRequest
from app.services import audit, report_content, tables
from app.services.assessments import latest_completed_run
from app.services.readiness import after_review, issue_states
from app.services.refs import user_refs

MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
    "html": "text/html; charset=utf-8",
    "zip": "application/zip",
}
FILE_TITLES = {
    ReportType.DATA_QUALITY: "datenqualitaetsbericht",
    ReportType.ISSUES: "befundbericht",
    ReportType.MAPPING: "mapping-bericht",
    ReportType.DATA_EXPORT: "datenexport",
}


def _load_mapping(session: Session, mapping_id: uuid.UUID | None) -> MappingProfile | None:
    if mapping_id is None:
        return None
    profile = session.get(MappingProfile, mapping_id)
    if profile is None:
        raise NotFoundError("Das Mapping-Profil wurde nicht gefunden.")
    return profile


def _load_run(session: Session, user: User, run_id: uuid.UUID | None) -> AssessmentRun:
    if run_id is None:
        raise ValidationFailedError("Für diesen Bericht ist eine Prüfung (run_id) anzugeben.")
    run = access.get_run(session, user, run_id)
    if run.status is not RunStatus.COMPLETED:
        raise ConflictError("Die Prüfung ist noch nicht abgeschlossen.", code="run_not_completed")
    return run


def _issues(session: Session, run: AssessmentRun) -> list[QualityIssue]:
    return list(
        session.scalars(
            select(QualityIssue)
            .where(QualityIssue.run_id == run.id)
            .order_by(
                QualityIssue.rule_code, QualityIssue.entity_type, QualityIssue.entity_id, QualityIssue.id
            )
        )
    )


def _render(content: report_content.Content, report_type: ReportType, fmt: ReportFormat) -> tuple[bytes, str]:
    """Returns (bytes, file extension)."""
    if fmt is ReportFormat.JSON:
        return tables.to_json(content.tables, content.info), "json"
    if fmt is ReportFormat.XLSX:
        return tables.to_xlsx(content.tables, content.info), "xlsx"
    if fmt is ReportFormat.HTML:
        return tables.to_html(content.title, content.lead, content.info, content.tables), "html"
    if report_type in (ReportType.ISSUES, ReportType.MAPPING):
        return tables.to_csv(content.tables[0]), "csv"
    # Several tables: one CSV per table without a comment line, notice and context in a text file.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        lines = [EXPORT_NOTICE, "", *(f"{k}: {tables.format_de(v)}" for k, v in content.info)]
        archive.writestr("HINWEIS.txt", "\r\n".join(lines).encode("utf-8-sig"))
        for table in content.tables:
            archive.writestr(f"{table.name}.csv", tables.to_csv(table, notice=False))
    return buffer.getvalue(), "zip"


def generate_report(session: Session, user: User, request: ReportRequest) -> ReportOut:
    if request.report_format is ReportFormat.HTML and request.report_type is ReportType.DATA_EXPORT:
        raise ValidationFailedError("Datenexporte gibt es als CSV, XLSX oder JSON.")
    if request.include_pii and not has_permission(user.role, Permission.PII_READ):
        raise ForbiddenError("Ihre Rolle darf personenbezogene Daten nicht im Klartext exportieren.")

    run: AssessmentRun | None = None
    if request.report_type in (ReportType.DATA_QUALITY, ReportType.ISSUES):
        run = _load_run(session, user, request.run_id)
        snapshot = access.get_snapshot(session, user, run.snapshot_id)
    else:
        if request.snapshot_id is None:
            raise ValidationFailedError("Für diesen Bericht ist eine Datenversion (snapshot_id) anzugeben.")
        snapshot = access.get_snapshot(session, user, request.snapshot_id)
    dataset = access.get_dataset(session, user, snapshot.dataset_id)

    if request.report_type is ReportType.DATA_QUALITY and run:
        reviewed, _ = after_review(session, run)
        duplicates = session.scalars(
            select(DuplicateCandidate).where(DuplicateCandidate.run_id == run.id)
        ).all()
        content = report_content.quality_report(
            session,
            dataset,
            snapshot,
            run,
            after_review=reviewed,
            issues=_issues(session, run),
            states=issue_states(session, run.id),
            duplicates=duplicates,
        )
    elif request.report_type is ReportType.ISSUES and run:
        content = report_content.issues_report(
            session, dataset, snapshot, run, issues=_issues(session, run), only_open=request.only_open
        )
    elif request.report_type is ReportType.MAPPING:
        mapping = _load_mapping(session, request.mapping_profile_id)
        if mapping is None:
            raise ValidationFailedError("Für den Mapping-Bericht ist ein Mapping-Profil anzugeben.")
        content = report_content.mapping_report(mapping)
    else:
        run = latest_completed_run(session, dataset.id, snapshot.id)
        content = report_content.data_export(
            session,
            dataset,
            snapshot,
            entity_types=[et for et in EntityType if not request.entity_types or et in request.entity_types],
            include_pii=request.include_pii,
            run=run,
            states=issue_states(session, run.id) if run else {},
            mapping=_load_mapping(session, request.mapping_profile_id),
        )

    data, extension = _render(content, request.report_type, request.report_format)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = re.sub(r"[^a-z0-9]+", "-", dataset.name.lower()).strip("-")[:60] or "datensatz"
    report = Report(
        dataset_id=dataset.id,
        run_id=run.id if run else None,
        snapshot_id=snapshot.id,
        report_type=request.report_type,
        report_format=request.report_format,
        filename=f"{FILE_TITLES[request.report_type]}_{name}_v{snapshot.version}_{stamp}.{extension}",
        media_type=MEDIA_TYPES[extension],
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        parameters={
            "only_open": request.only_open,
            "include_pii": request.include_pii,
            "entity_types": [e.value for e in request.entity_types or []],
            "mapping_profile_id": str(request.mapping_profile_id) if request.mapping_profile_id else None,
        },
        created_by=user.id,
        content=data,
    )
    session.add(report)
    session.flush()
    audit.record(
        session,
        user,
        "report.generated",
        "report",
        report.id,
        dataset_id=dataset.id,
        report_type=report.report_type.value,
        report_format=report.report_format.value,
        include_pii=request.include_pii,
    )
    session.commit()
    return _to_out(session, [(report, dataset.name, snapshot.version)])[0]


def _to_out(session: Session, rows: list[tuple[Report, str, int]]) -> list[ReportOut]:
    people = user_refs(session, (r.created_by for r, _, _ in rows))
    return [
        ReportOut(
            id=r.id,
            dataset_id=r.dataset_id,
            dataset_name=name,
            snapshot_version=version,
            run_id=r.run_id,
            report_type=r.report_type,
            report_format=r.report_format,
            filename=r.filename,
            size_bytes=r.size_bytes,
            sha256=r.sha256,
            parameters=r.parameters,
            created_at=r.created_at,
            created_by=people[r.created_by],
        )
        for r, name, version in rows
    ]


def _ensure_may_open(user: User, report: Report) -> None:
    if report.parameters.get("include_pii") and not has_permission(user.role, Permission.PII_READ):
        raise ForbiddenError("Dieser Bericht enthält personenbezogene Daten im Klartext.")


def list_reports(
    session: Session, user: User, *, dataset_id: uuid.UUID | None, page: int, page_size: int
) -> Page[ReportOut]:
    query = (
        select(Report, Dataset.name, DatasetSnapshot.version)
        .join(Dataset, Dataset.id == Report.dataset_id)
        .join(DatasetSnapshot, DatasetSnapshot.id == Report.snapshot_id)
        .where(access.dataset_filter(user))
    )
    if dataset_id:
        access.get_dataset(session, user, dataset_id)
        query = query.where(Report.dataset_id == dataset_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.execute(
        query.order_by(Report.created_at.desc(), Report.id).limit(page_size).offset((page - 1) * page_size)
    ).all()
    items = _to_out(session, [(r, name, version) for r, name, version in rows])
    return Page(items=items, total=total, page=page, page_size=page_size)


def download(session: Session, user: User, report_id: uuid.UUID) -> Report:
    report = access.get_report(session, user, report_id)
    _ensure_may_open(user, report)
    audit.record(session, user, "report.downloaded", "report", report.id, dataset_id=report.dataset_id)
    session.commit()
    return report


def delete(session: Session, user: User, report_id: uuid.UUID) -> None:
    report = access.get_report(session, user, report_id)
    if report.created_by != user.id and not has_permission(user.role, Permission.USER_MANAGE):
        raise ForbiddenError("Berichte löschen können nur die erstellende Person oder die Administration.")
    audit.record(
        session,
        user,
        "report.deleted",
        "report",
        report.id,
        dataset_id=report.dataset_id,
        age_days=(utcnow() - report.created_at).days,
    )
    session.delete(report)
    session.commit()
