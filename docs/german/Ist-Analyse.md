# Ist-Analyse

Das Szenario ist erfunden. Es beschreibt typische Schwierigkeiten bei Stammdaten eines Energieversorgers und dient als Grundlage der Demo.
Es ist keine Auswertung eines echten Unternehmens.

## 1. Unternehmen und Systeme

Die Nordlicht Energie Demo GmbH beliefert Kundinnen und Kunden mit Strom und Gas. Vertrags-, Technik- und Marktdaten liegen in einem
IS-U-System. Vor einer Übernahme werden Auszüge als Dateien bereitgestellt und bisher in Tabellen geprüft.

## 2. Heutiger Ablauf

```mermaid
flowchart LR
    A[Auszug aus dem Quellsystem] --> B[Tabelle per E-Mail]
    B --> C[Prüfung von Hand]
    C --> D[Rückfragen an Fachbereiche]
    D --> E[Korrektur in der Tabelle]
    E --> B
```

## 3. Schwachstellen

| Nr. | Schwachstelle | Folge |
| --- | --- | --- |
| S1 | Jede Person prüft nach eigenen Kriterien | Ergebnisse sind nicht vergleichbar |
| S2 | Tabellen werden überschrieben | Der Ausgangszustand ist verloren |
| S3 | Beziehungen zwischen Dateien werden kaum geprüft | Verwaiste Verträge und Geräte fallen erst beim Laden auf |
| S4 | Schreibweisen unterscheiden sich, zum Beispiel „Straße“ und „Str.“ | Dubletten bleiben unentdeckt |
| S5 | Führende Nullen gehen in Tabellenprogrammen verloren | Schlüssel passen nicht mehr zusammen |
| S6 | Entscheidungen stehen in E-Mails | Es ist unklar, wer was freigegeben hat |
| S7 | Dateien mit Kontaktdaten liegen in Postfächern | Zugriff und Löschung sind nicht steuerbar |
| S8 | Es gibt keine gemeinsame Aussage zur Migrationsreife | Der Zeitplan beruht auf Schätzungen |

## 4. Datenlage der Demo

Der Testbestand enthält 6.859 Datensätze in 13 Gruppen. Er ist aus einem fehlerfreien Bestand entstanden, in den Fehler gezielt eingebaut
wurden. Das Manifest nennt 265 erwartete Befunde und 17 Dublettenpaare.

| Art des Problems | Regeln | Erwartete Befunde |
| --- | --- | ---: |
| Fehlende Pflichtangaben und Zuordnungen | DQ-001, DQ-014, DQ-016, DQ-017, DQ-020 | 71 |
| Beziehungen ohne gültiges Ziel, verwaiste Datensätze | DQ-003, DQ-004, DQ-005, DQ-008, DQ-009, DQ-010, DQ-019 | 96 |
| Mögliche Dubletten und mehrfach vergebene Marktlokations-IDs | DQ-002, DQ-013 | 21 |
| Fehler in Zeiträumen und Formaten | DQ-006, DQ-012, DQ-018 | 35 |
| Widersprüche zwischen Objekten | DQ-007, DQ-011, DQ-015 | 42 |

Die Zahlen beschreiben nur die synthetischen Daten. Sie erlauben keine Aussage über echte Bestände.

## 5. Handlungsbedarf

Gebraucht werden einheitliche Regeln, unveränderliche Versionen, geregelte Entscheidungen, Schutz personenbezogener Daten und eine
nachvollziehbare Bewertung. Das [Soll-Konzept](Soll-Konzept.md) beschreibt den künftigen Ablauf.
