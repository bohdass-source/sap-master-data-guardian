"""Explanations, summaries and ticket drafts for findings that the rules engine already stored.

Flow: load issue -> collect verified facts -> provider -> validate -> store audit metadata.
"""

import hashlib
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date

import httpx
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import templates
from app.ai.facts import CHILDREN, FactSheet, filled_state, masked_labels
from app.ai.providers import (
    OFFLINE_LABEL,
    OfflineProvider,
    ProviderError,
    Task,
    build_prompt,
    choose_provider,
    is_external,
)
from app.core.clock import format_date
from app.core.config import Settings
from app.core.errors import ConflictError
from app.domain.catalog import CATALOG
from app.domain.enums import AIProvider, EntityType, IssueStatus, MarketObjectType, RunStatus
from app.domain.labels import EVIDENCE_KEY_DE, EVIDENCE_VALUE_DE
from app.models import ENTITY_MODELS, AIGeneration, AssessmentRun, QualityIssue, User
from app.repositories import access
from app.repositories.snapshots import get_record
from app.schemas.ai import (
    AIStatus,
    ExplainIssueResponse,
    GenerationMeta,
    IssueExplanation,
    PrioritiesOut,
    PriorityItem,
    SummarizeResponse,
    TicketDraft,
    TicketDraftResponse,
)
from app.schemas.ai import AssessmentSummary as Summary
from app.schemas.assessments import ReadinessResult, RunMetrics
from app.services import audit

# Evidence values that hold business keys of other records.
_KEY_EVIDENCE = frozenset(
    {"reference", "other_record", "other_records", "installation", "parent", "left", "right"}
    | {"connection_object_of_location", "connection_object_of_installation"}
)


@dataclass(slots=True)
class IssueContext:
    issue: QualityIssue
    sheet: FactSheet
    dependencies: list[str]
    record_label: str


_MARKET_OBJECTS = {
    EntityType.MARKET_LOCATION: MarketObjectType.MALO,
    EntityType.METERING_LOCATION: MarketObjectType.MELO,
}


def count_children(
    session: Session, snapshot_id: uuid.UUID, entity_type: EntityType, keys: Sequence[str]
) -> dict[EntityType, int]:
    """Number of records per child entity that reference one of `keys` directly."""
    counts: dict[EntityType, int] = {}
    for child, field_name in CHILDREN[entity_type]:
        model = ENTITY_MODELS[child]
        found = session.scalar(
            select(func.count())
            .select_from(model)
            .where(model.snapshot_id == snapshot_id, getattr(model, field_name).in_(keys))
        )
        if found:
            counts[child] = counts.get(child, 0) + found
    if market_object := _MARKET_OBJECTS.get(entity_type):
        # The catalogue has no fixed reference here: the type column decides about the parent.
        pod = ENTITY_MODELS[EntityType.POD_ASSIGNMENT]
        found = session.scalar(
            select(func.count())
            .select_from(pod)
            .where(
                pod.snapshot_id == snapshot_id,
                pod.market_object_type == market_object,
                pod.market_object_key.in_(keys),
            )
        )
        if found:
            counts[EntityType.POD_ASSIGNMENT] = found
    return counts


def _dependency_text(entity_type: EntityType, count: int) -> str:
    definition = CATALOG[entity_type]
    label = definition.label_de if count == 1 else definition.label_de_plural
    return (
        f"{count} {label} verweisen direkt auf diesen Datensatz"
        if count != 1
        else (f"1 {label} verweist direkt auf diesen Datensatz")
    )


def evidence_label(entity_type: EntityType, key: str) -> str:
    names = CATALOG[entity_type].field_names
    return EVIDENCE_KEY_DE.get(key) or (CATALOG[entity_type].field(key).label_de if key in names else key)


def evidence_text(entity_type: EntityType, key: str, value: object) -> str:
    """Readable German value. Evidence is stored with technical codes and ISO dates."""
    if isinstance(value, bool):
        return "ja" if value else "nein"
    if isinstance(value, list):
        return ", ".join(evidence_text(entity_type, key, item) for item in value)
    text = str(value)
    if key == "matching_fields" and text in CATALOG[entity_type].field_names:
        return CATALOG[entity_type].field(text).label_de
    if key.endswith("_entity") or key == "expected":
        return CATALOG[EntityType(text)].label_de if text in EntityType else text
    if key in ("reason", "method", "scope"):
        return EVIDENCE_VALUE_DE.get(text, text)
    try:
        return format_date(date.fromisoformat(text)) if len(text) == 10 and text[4] == "-" else text
    except ValueError:
        return text


def _issue_context(session: Session, issue: QualityIssue) -> IssueContext:
    rule = issue.rule_version.rule
    entity = CATALOG[issue.entity_type]
    record_label = f"{entity.label_de} {issue.entity_id}"
    rule_source = f"Regel {issue.rule_code} v{issue.rule_version.version}"
    sheet = FactSheet()
    sheet.protect(issue.entity_id)
    sheet.add("Befund", issue.description, rule_source)
    sheet.add("Regel", f"{issue.rule_code} {rule.name_de}", rule_source)
    sheet.add(
        "Schweregrad",
        {"critical": "kritisch", "high": "hoch", "medium": "mittel", "low": "niedrig"}[issue.severity.value],
        rule_source,
    )
    sheet.add("Blockiert die Freigabe", "ja" if issue.blocking else "nein", "Migrationsprofil der Prüfung")
    sheet.add("Betroffener Datensatz", record_label, "Datenversion")
    if issue.field:
        sheet.add("Betroffenes Feld", entity.field(issue.field).label_de, "Datenversion")
    for key, value in issue.evidence.items():
        if value is None or value == [] or isinstance(value, dict):
            continue
        if key in _KEY_EVIDENCE:
            for item in value if isinstance(value, list) else [value]:
                sheet.protect(item)
        text = evidence_text(issue.entity_type, key, value)
        sheet.add(evidence_label(issue.entity_type, key), text, f"Nachweis zu {rule_source}")

    children = count_children(session, issue.snapshot_id, issue.entity_type, [issue.entity_id])
    dependencies = [_dependency_text(child, n) for child, n in children.items()]
    for text in dependencies:
        sheet.add("Abhängigkeit", text, "Datenversion")

    record = get_record(session, issue.snapshot_id, issue.entity_type, issue.entity_id)
    if record:
        _, empty = filled_state(issue.entity_type, record)
        if empty:
            sheet.add("Leere Felder", ", ".join(empty), "Datenversion")
        sheet.masked_fields.update(masked_labels(issue.entity_type, record))
    sheet.add("Vorgeschlagenes Vorgehen", issue.proposed_action, rule_source)
    return IssueContext(issue, sheet, dependencies, record_label)


def _generate[T: BaseModel](
    session: Session,
    user: User,
    settings: Settings,
    task: Task[T],
    subject_id: uuid.UUID,
    dataset_id: uuid.UUID,
    transport: httpx.BaseTransport | None,
) -> tuple[T, GenerationMeta]:
    choice = choose_provider(settings, transport)
    provider = choice.provider
    task = replace(task, pseudonymize=choice.external)
    fallback = choice.blocked_reason
    prompt = build_prompt(task)
    # Do not keep a database transaction open while waiting for a model.
    session.commit()
    started = time.perf_counter()
    try:
        result = provider.generate(task)
    except ProviderError as exc:
        fallback = str(exc)
        provider = OfflineProvider()
        result = provider.generate(task)
    generation = AIGeneration(
        kind=task.kind,
        subject_id=subject_id,
        dataset_id=dataset_id,
        requested_by=user.id,
        provider=provider.provider,
        model=provider.model,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        masked_fields=sorted(task.sheet.masked_fields),
        fallback_reason=fallback,
        duration_ms=round((time.perf_counter() - started) * 1000),
    )
    session.add(generation)
    session.flush()
    audit.record(
        session,
        user,
        "ai.generated",
        "ai_generation",
        generation.id,
        dataset_id=dataset_id,
        kind=task.kind,
        provider=provider.provider.value,
        model=provider.model,
        fallback=fallback is not None,
    )
    session.commit()
    meta = GenerationMeta(
        generation_id=generation.id,
        provider=provider.provider,
        provider_label=provider.label,
        is_language_model=provider.is_language_model,
        model=provider.model,
        fallback_reason=fallback,
        masked_fields=generation.masked_fields,
        question_answered=bool(task.question) and provider.is_language_model,
        created_at=generation.created_at,
    )
    return result, meta


def explain_issue(
    session: Session,
    user: User,
    settings: Settings,
    issue_id: uuid.UUID,
    question: str | None,
    transport: httpx.BaseTransport | None = None,
) -> ExplainIssueResponse:
    issue = access.get_issue(session, user, issue_id)
    context = _issue_context(session, issue)
    rule = issue.rule_version.rule
    task = Task(
        kind="issue_explanation",
        instruction=(
            "Erkläre den Befund: Zusammenfassung, Bedeutung für eine Datenmigration, Abhängigkeiten, empfohlene "
            "Schritte und Grenzen der Aussage. Gehe auf die Frage ein, falls eine gestellt ist."
        ),
        output=IssueExplanation,
        sheet=context.sheet,
        question=question.strip() if question and question.strip() else None,
        template=lambda: templates.explain_issue(
            rule_code=issue.rule_code,
            rule_name=rule.name_de,
            description=issue.description,
            guidance=rule.remediation_guidance,
            proposed_action=issue.proposed_action,
            blocking=issue.blocking,
            dependencies=context.dependencies,
            cited=[f.id for f in context.sheet.facts],
        ),
    )
    result, meta = _generate(session, user, settings, task, issue.id, issue.dataset_id, transport)
    return ExplainIssueResponse(result=result, facts=context.sheet.facts, meta=meta)


def draft_ticket(
    session: Session,
    user: User,
    settings: Settings,
    issue_id: uuid.UUID,
    transport: httpx.BaseTransport | None = None,
) -> TicketDraftResponse:
    issue = access.get_issue(session, user, issue_id)
    context = _issue_context(session, issue)
    rule = issue.rule_version.rule
    task = Task(
        kind="ticket_draft",
        instruction="Entwirf ein Ticket für das Migrationsprojekt mit Titel, Beschreibung und Abnahmekriterien.",
        output=TicketDraft,
        sheet=context.sheet,
        template=lambda: templates.ticket(
            rule_code=issue.rule_code,
            rule_name=rule.name_de,
            description=issue.description,
            record_label=context.record_label,
            proposed_action=issue.proposed_action,
            dependencies=context.dependencies,
            cited=[f.id for f in context.sheet.facts],
        ),
    )
    result, meta = _generate(session, user, settings, task, issue.id, issue.dataset_id, transport)
    return TicketDraftResponse(result=result, facts=context.sheet.facts, meta=meta)


def _completed_run(session: Session, user: User, run_id: uuid.UUID) -> tuple[AssessmentRun, RunMetrics]:
    run = access.get_run(session, user, run_id)
    if run.status is not RunStatus.COMPLETED or run.metrics is None or run.readiness is None:
        raise ConflictError("Die Prüfung ist noch nicht abgeschlossen.", code="run_not_completed")
    return run, RunMetrics.model_validate(run.metrics)


def _de(value: float | None) -> str:
    return "nicht berechnet" if value is None else f"{value:.1f}".replace(".", ",")


def summarize_run(
    session: Session,
    user: User,
    settings: Settings,
    run_id: uuid.UUID,
    transport: httpx.BaseTransport | None = None,
) -> SummarizeResponse:
    run, metrics = _completed_run(session, user, run_id)
    readiness = ReadinessResult.model_validate(run.readiness)
    top = sorted((r for r in metrics.rules if r.findings), key=lambda r: (-r.findings, r.rule_code))[:5]
    sheet = FactSheet()
    source = f"Prüfung vom {format_date(run.as_of_date)}"
    sheet.add("Geprüfte Datensätze", metrics.total_records, source)
    sheet.add("Befunde gesamt", metrics.issues_total, source)
    sheet.add("Blockierende Befunde", metrics.blocking_issues, source)
    sheet.add("Referenzverletzungen", metrics.reference_violations, source)
    sheet.add("Datensätze in Dublettenkandidaten", metrics.duplicate_candidates, source)
    sheet.add("Vollständigkeit in Prozent", _de(metrics.completeness_percent), source)
    sheet.add("Readiness-Score", _de(run.score), source)
    for rule in top:
        sheet.add(f"Regel {rule.rule_code}", f"{rule.name_de}: {rule.findings} Befunde", source)
    for reason in readiness.reasons[:8]:
        sheet.add("Grund für die Einstufung", reason.message_de, source)

    steps = [f"{r.name_de} ({r.rule_code}) bearbeiten: {r.findings} Befunde." for r in top[:3]]
    if metrics.duplicate_candidates:
        steps.append("Dublettenkandidaten fachlich prüfen und Entscheidung dokumentieren.")
    steps.append(
        "Bereinigte Version erstellen und erneut prüfen."
        if metrics.issues_total
        else "Technische Prüfung des Zielsystems durch das Projektteam einplanen."
    )
    task = Task(
        kind="assessment_summary",
        instruction="Fasse das Prüfergebnis für die Projektleitung zusammen: Kernaussage, wichtigste Befunde, nächste Schritte.",
        output=Summary,
        sheet=sheet,
        template=lambda: templates.summarize(
            headline=(
                f"Geprüft wurden {metrics.total_records} Datensätze. Die Regeln meldeten {metrics.issues_total} "
                f"Befunde, davon {metrics.blocking_issues} blockierende. Der Readiness-Score beträgt {_de(run.score)}."
            ),
            findings=[f"{r.name_de} ({r.rule_code}): {r.findings} Befunde" for r in top],
            steps=steps,
            cited=[f.id for f in sheet.facts],
        ),
    )
    result, meta = _generate(session, user, settings, task, run.id, run.dataset_id, transport)
    return SummarizeResponse(result=result, facts=sheet.facts, meta=meta)


_SEVERITY_WEIGHT = {"critical": 8, "high": 4, "medium": 2, "low": 1}
PRIORITY_METHOD_DE = (
    "Punkte = Anzahl offener Befunde × Gewicht des Schweregrads (kritisch 8, hoch 4, mittel 2, niedrig 1) "
    "+ 5 je blockierendem Befund + 1 je direkt abhängigem Datensatz. Eigene Rechenregel der Anwendung, "
    "kein KI-Modell und keine SAP-Methodik."
)


def priorities(session: Session, user: User, run_id: uuid.UUID) -> PrioritiesOut:
    run, metrics = _completed_run(session, user, run_id)
    names = {r.rule_code: r.name_de for r in metrics.rules}
    rows = session.execute(
        select(
            QualityIssue.rule_code,
            QualityIssue.severity,
            QualityIssue.blocking,
            QualityIssue.entity_type,
            QualityIssue.entity_id,
        ).where(
            QualityIssue.run_id == run.id, QualityIssue.status.in_([IssueStatus.OPEN, IssueStatus.IN_REVIEW])
        )
    ).all()
    grouped: dict[str, list[tuple[int, bool, EntityType, str]]] = {}
    for code, severity, blocking, entity_type, key in rows:
        grouped.setdefault(code, []).append((_SEVERITY_WEIGHT[severity.value], blocking, entity_type, key))

    items: list[PriorityItem] = []
    for code, found in grouped.items():
        keys: dict[EntityType, set[str]] = {}
        for _, _, entity_type, key in found:
            keys.setdefault(entity_type, set()).add(key)
        dependent = sum(
            sum(count_children(session, run.snapshot_id, et, sorted(ks)).values()) for et, ks in keys.items()
        )
        blocking_count = sum(1 for f in found if f[1])
        score = float(sum(f[0] for f in found) + 5 * blocking_count + dependent)
        items.append(
            PriorityItem(
                rank=0,
                rule_code=code,
                rule_name=names.get(code, code),
                findings=len(found),
                blocking=blocking_count,
                dependent_records=dependent,
                priority_score=score,
                reason_de=(
                    f"{len(found)} offene Befunde, davon {blocking_count} blockierend; "
                    f"{dependent} direkt abhängige Datensätze"
                ),
            )
        )
    items.sort(key=lambda i: (-i.priority_score, i.rule_code))
    ranked = [item.model_copy(update={"rank": n}) for n, item in enumerate(items, start=1)]
    return PrioritiesOut(run_id=run.id, method_de=PRIORITY_METHOD_DE, items=ranked)


def status(settings: Settings, transport: httpx.BaseTransport | None = None) -> AIStatus:
    """Real check: Ollama is asked for its models. OpenAI is not called without a user request."""
    choice = choose_provider(settings, transport)
    provider = choice.provider
    state = "ready"
    if choice.blocked_reason:
        state, message = "blocked_by_configuration", f"{choice.blocked_reason} Es werden Vorlagen verwendet."
    elif provider.provider is AIProvider.OFFLINE:
        message = (
            "Erläuterungen entstehen aus festen Vorlagen und gespeicherten Fakten. Kein KI-Modell aktiv."
        )
    elif provider.provider is AIProvider.OLLAMA:
        try:
            with httpx.Client(timeout=3.0, transport=transport, trust_env=False) as client:
                tags = (
                    client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags").raise_for_status().json()
                )
            installed = {m["name"] for m in tags["models"]}
            if settings.ollama_model in installed or f"{settings.ollama_model}:latest" in installed:
                message = "Ollama ist erreichbar und das Modell ist installiert."
            else:
                state, message = "unavailable", "Das konfigurierte Modell ist in Ollama nicht installiert."
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            state, message = "unavailable", "Ollama ist nicht erreichbar. Es werden Vorlagen verwendet."
    else:
        message = "OpenAI ist konfiguriert. Die Verbindung wird erst bei einer Anfrage geprüft."
    offline = state != "ready"
    return AIStatus(
        configured_provider=settings.ai_provider,
        active_provider=AIProvider.OFFLINE if offline else provider.provider,
        provider_label=OFFLINE_LABEL if offline else provider.label,
        model=provider.model,
        external_data_transfer=not choice.blocked_reason and is_external(settings),
        status=state,
        message_de=message,
    )
