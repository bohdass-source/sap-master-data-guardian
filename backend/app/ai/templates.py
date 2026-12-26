"""Deterministic German texts. These are templates, not the output of a language model."""

from collections.abc import Sequence

from app.schemas.ai import AssessmentSummary, IssueExplanation, TicketDraft

# Why a violation matters when data is transferred. Keyed by rule so that nothing is guessed.
IMPACT: dict[str, str] = {
    "DQ-001": "Ohne Pflichtangaben zur Identität lässt sich der Geschäftspartner im Ziel nicht sauber anlegen oder zuordnen.",
    "DQ-002": "Doppelt übernommene Geschäftspartner verteilen Konten und Verträge auf mehrere Stammsätze. Ob es sich um dieselbe Person oder Firma handelt, muss ein Mensch entscheiden.",
    "DQ-003": "Ein Vertragskonto braucht einen Geschäftspartner. Ohne auflösbare Referenz kann es nicht zusammen mit seinem Partner übernommen werden.",
    "DQ-004": "Ein Vertrag gehört zu genau einem Vertragskonto. Fehlt es, fehlt dem Vertrag die kaufmännische Zuordnung.",
    "DQ-005": "Der Vertrag verbindet Vertragskonto und Anlage. Ohne Anlage fehlt der Bezug zur technischen Seite.",
    "DQ-006": "Ein ungültiger Vertragszeitraum macht unklar, ob und wann der Vertrag aktiv ist.",
    "DQ-007": "Einer Anlage ist zu einem Zeitpunkt nur ein Vertrag zugeordnet. Überlappungen lassen offen, welcher Vertrag gilt.",
    "DQ-008": "Ein Geräteplatz liegt in einem Anschlussobjekt und erhält darüber seine Adresse. Ohne diese Referenz fehlt der Standort.",
    "DQ-009": "Eine Verbrauchsstelle gehört zu einem Anschlussobjekt. Ohne diese Referenz fehlt der Kette bis zum Vertrag die Basis.",
    "DQ-010": "Eine Anlage gehört zu einer Verbrauchsstelle. Ohne diese Referenz ist der Ort der Versorgung unbekannt.",
    "DQ-011": "Eine auffällige Gerätezuordnung kann dazu führen, dass Messwerte dem falschen Ort zugerechnet werden.",
    "DQ-012": "Die Marktlokations-ID ist der Schlüssel in der Marktkommunikation. Mit falschem Format ist die Marktlokation nicht eindeutig ansprechbar.",
    "DQ-013": "Eine mehrfach verwendete Marktlokations-ID ordnet verschiedene Datensätze derselben Marktlokation zu.",
    "DQ-014": "Ohne Zuordnung ist nicht nachvollziehbar, welche Messung zu welcher Marktlokation gehört. Pauschalanlagen ohne Messung sind eine zulässige Ausnahme.",
    "DQ-015": "Widersprüchliche Sparten verhindern eine eindeutige Zuordnung zu Strom oder Gas.",
    "DQ-016": "Unvollständige oder auffällige Adressen erschweren die Zuordnung von Standorten und Partnern.",
    "DQ-017": "Ohne die geforderten Zählerattribute ist das Gerät nicht eindeutig beschrieben.",
    "DQ-018": "Widersprüchliche Gültigkeiten machen unklar, welche Zuordnung zu einem Stichtag gilt.",
    "DQ-019": "Verwaiste Datensätze haben keinen Bezug zum übrigen Bestand. Zu klären ist, ob sie noch benötigt werden.",
    "DQ-020": "Das gewählte Migrationsprofil verlangt dieses Feld. Ohne Wert ist der definierte Umfang nicht erfüllt.",
    "DQ-021": "Lange nicht geänderte Datensätze können veraltet sein. Das ist ein Hinweis und kein nachgewiesener Fehler.",
}
DEFAULT_IMPACT = "Der Befund weicht von einer Regel des gewählten Profils ab und sollte vor einer Übernahme geklärt werden."

LIMITATIONS = (
    "Diese Erläuterung wurde aus festen Vorlagen und gespeicherten Fakten zusammengesetzt. Sie bewertet weder "
    "Customizing noch Release des Zielsystems. Die Entscheidung trifft eine fachlich verantwortliche Person."
)


def explain_issue(
    *,
    rule_code: str,
    rule_name: str,
    description: str,
    guidance: str,
    proposed_action: str,
    blocking: bool,
    dependencies: Sequence[str],
    cited: Sequence[str],
) -> IssueExplanation:
    effect = (
        "Der Befund blockiert die Freigabe im gewählten Profil."
        if blocking
        else "Der Befund blockiert die Freigabe im gewählten Profil nicht, fließt aber in die Bewertung ein."
    )
    steps = [proposed_action]
    if guidance and guidance != proposed_action:
        steps.append(guidance)
    steps += [
        "Korrektur vorschlagen und durch eine zweite Person freigeben lassen.",
        "Bereinigte Version erstellen und die Prüfung wiederholen.",
    ]
    return IssueExplanation(
        summary=f"Regel {rule_code} ({rule_name}) hat angeschlagen: {description}"[:1200],
        migration_impact=f"{IMPACT.get(rule_code, DEFAULT_IMPACT)} {effect}",
        dependencies=list(dependencies)[:10],
        recommended_steps=steps[:10],
        cited_facts=list(cited),
        limitations=LIMITATIONS,
    )


def ticket(
    *,
    rule_code: str,
    rule_name: str,
    description: str,
    record_label: str,
    proposed_action: str,
    dependencies: Sequence[str],
    cited: Sequence[str],
) -> TicketDraft:
    lines = [
        f"Befund: {description}",
        f"Regel: {rule_code} {rule_name}",
        f"Betroffen: {record_label}",
        f"Auswirkung: {IMPACT.get(rule_code, DEFAULT_IMPACT)}",
    ]
    if dependencies:
        lines.append("Abhängigkeiten: " + "; ".join(dependencies))
    lines.append(f"Vorgeschlagenes Vorgehen: {proposed_action}")
    return TicketDraft(
        title=f"[{rule_code}] {rule_name}: {record_label}"[:200],
        description="\n".join(lines)[:4000],
        acceptance_criteria=[
            "Die Ursache ist geklärt und im Befund dokumentiert.",
            "Die Korrektur wurde von einer zweiten Person freigegeben.",
            f"Eine erneute Prüfung der bereinigten Version meldet {rule_code} für diesen Datensatz nicht mehr.",
        ],
        cited_facts=list(cited),
    )


def summarize(
    *, headline: str, findings: Sequence[str], steps: Sequence[str], cited: Sequence[str]
) -> AssessmentSummary:
    return AssessmentSummary(
        summary=headline[:2000],
        key_findings=list(findings)[:10] or ["Die aktiven Regeln haben keine Befunde gemeldet."],
        next_steps=list(steps)[:10],
        cited_facts=list(cited),
    )
