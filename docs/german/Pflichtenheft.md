# Pflichtenheft

Umsetzung der Anforderungen aus dem [Lastenheft](Lastenheft.md) in Version 0.1.0. Beschrieben ist nur, was vorhanden ist. Offene Punkte
stehen in Abschnitt 6.

## 1. Systemüberblick

| Baustein | Technik | Aufgabe |
| --- | --- | --- |
| Oberfläche | Next.js, React, TypeScript | Bedienung auf Deutsch |
| API | Python, FastAPI | Fachlogik, Rechte, Protokoll |
| Worker | RQ mit Redis | Prüfungen im Hintergrund |
| Datenbank | PostgreSQL | Versionen, Befunde, Entscheidungen |
| Testquelle | eigener lokaler Dienst | zeigt den lesenden Abruf über HTTP, bildet keine SAP-Schnittstelle nach |

Technische Einzelheiten: [architecture.md](../architecture.md).

## 2. Umsetzung der Anforderungen

| Anforderung | Umsetzung |
| --- | --- |
| LH-01 | Seite *Datenimport*; bis zu 13 Dateien, je Datei höchstens 10 MB und 50.000 Zeilen (einstellbar); Spalten werden erkannt und können zugeordnet werden |
| LH-02 | Prüfergebnis je Zeile, Fehlerliste als CSV; Übernahme nur mit ausdrücklicher Bestätigung, wenn Zeilen abgelehnt wurden |
| LH-03 | Unveränderliche Versionen; die Datenbank weist Änderungen ab |
| LH-04 | Regeln DQ-001 bis DQ-021, beschrieben in [data-quality-rules.md](../data-quality-rules.md) |
| LH-05 | Befundseite mit Regel, Regelversion, Nachweis, maskiertem Datensatz und Vorgehen |
| LH-06 | Seite *Dublettenprüfung* mit Feldvergleich; der Wert ist eine Ähnlichkeit, keine Wahrscheinlichkeit |
| LH-07 | Status, Zuweisung, Kommentare und Verlauf je Befund |
| LH-08 | Vorschlag, Freigabe durch eine zweite Person, danach neue bereinigte Version |
| LH-09 | Vier Profile, anpassbar; Score mit Formel, Sperrgründe, Stand *Bei Prüfung* und *Nach Review* |
| LH-10 | Datenqualitätsbericht (auch HTML), Befundliste, Mapping-Bericht, Datenexport |
| LH-11 | Feste Vorlagen als Standard; optional Ollama lokal oder OpenAI; Ausgaben werden geprüft, sonst greift die Vorlage |
| LH-12 | Eigene Objekte und zwei Zuordnungstabellen; Regeln DQ-012 bis DQ-015 |
| LH-13 | Lesender Adapter für S/4HANA mit eigener Konfiguration; nur mit nachgestellten Antworten getestet |
| LH-14 | Knopf *Ändern* je Zeile der neuesten Version, Reiter *Änderungsvorschläge*, danach neue Version |
| LH-20, LH-21 | Automatische Prüfung der Barrierefreiheit mit axe auf Desktop- und Smartphone-Breite |
| LH-22, LH-23 | Sechs Rollen, Rechteprüfung in der API, Maskierung nach Feldkatalog, siehe [security.md](../security.md) |
| LH-24 | Docker Compose ohne externe Dienste |
| LH-25 | Stichtag wird je Prüfung gespeichert; Befunde verweisen auf die Regelversion |

## 3. Ablauf eines Befunds

```mermaid
stateDiagram-v2
    state "Offen" as o
    state "In Prüfung" as r
    state "Zur Korrektur freigegeben" as a
    state "Gelöst" as g
    state "Korrektur abgelehnt" as x
    state "Kein Fehler" as f
    state "Akzeptiert" as w
    [*] --> o
    o --> r
    r --> a
    a --> g
    r --> x
    r --> f
    r --> w
    a --> r
    x --> r
    f --> r
    w --> r
```

Ablehnung, *Kein Fehler* und *Akzeptiert* verlangen eine Begründung. *Gelöst* wird ein Befund mit freigegebenem Vorschlag durch das
Erstellen der bereinigten Version.

## 4. Bewertung

Der Score ist ein gewichteter Mittelwert aus Vollständigkeit (25), Gültigkeit (20), referenzieller Integrität (30), Eindeutigkeit (15) und
Konsistenz, Aktualität und Profilvorgaben (10). Die Gewichte sind Vorschläge dieses Projekts. Unabhängig vom Score verhindert jeder offene
blockierende Befund den Status *Bereit für technische Prüfung*. Einzelheiten: [migration-readiness.md](../migration-readiness.md).

## 5. Schnittstellen und Ausgaben

- REST-API unter `/api/v1`; die Beschreibung steht lokal unter <http://localhost:8010/docs>.
- Exporte tragen den Hinweis „Prepared Data Quality Export — Not a Certified SAP Migration Template“.
- Mapping-Status: *Nicht zugeordnet*, *Zugeordnet*, *Validiert*, *Prüfung durch SAP-Beratung nötig*.

## 6. Nicht umgesetzt

- Verbindung zu einem echten SAP-System
- Zusammenführen von Geschäftspartnern
- Zeitscheiben, mehrere Partner je Vertragskonto, Partnerrollen
- Prüfung des Formats der Messlokations-ID
- Einmalanmeldung, zweiter Faktor, zeitgesteuerter Löschlauf
- Semantischer Vergleich mit einem echten Modell wurde nicht erprobt
