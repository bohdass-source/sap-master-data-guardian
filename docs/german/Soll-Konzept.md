# Soll-Konzept

Dieses Konzept beschreibt den künftigen Ablauf mit der Anwendung. Es antwortet auf die Schwachstellen S1 bis S8 der
[Ist-Analyse](Ist-Analyse.md).

## 1. Zielbild

```mermaid
flowchart LR
    A[Auszug oder lesende Quelle] --> B[Import mit Vorprüfung]
    B --> C[Unveränderliche Version]
    C --> D[Prüfung nach Regeln]
    D --> E[Befunde und Dubletten]
    E --> F[Klärung und Vorschlag]
    F --> G[Freigabe durch zweite Person]
    G --> H[Bereinigte Version]
    H --> D
    D --> I[Bewertung und Bericht]
```

Die Migration selbst bleibt außerhalb der Anwendung.

## 2. Vom Problem zur Lösung

| Schwachstelle | Künftige Lösung |
| --- | --- |
| S1 Uneinheitliche Kriterien | 21 versionierte Regeln und ein gemeinsames Migrationsprofil |
| S2 Überschriebene Tabellen | Jeder Import und jede Bereinigung erzeugt eine neue Version |
| S3 Ungeprüfte Beziehungen | Regeln für alle Verweise zwischen den 13 Datengruppen |
| S4 Unerkannte Dubletten | Vergleich nach Normalisierung und Ähnlichkeit, Entscheidung durch Menschen |
| S5 Verlorene Nullen | Schlüssel werden durchgehend als Text behandelt |
| S6 Entscheidungen per E-Mail | Status, Begründung, Person und Zeitpunkt stehen am Befund |
| S7 Dateien in Postfächern | Rollen, Freigabe je Datenbestand, Maskierung, Löschlauf |
| S8 Unklare Migrationsreife | Bewertung mit Score, Sperrgründen und offener Berechnung |

## 3. Aufgabenverteilung

| Schritt | Verantwortlich | Ergebnis |
| --- | --- | --- |
| Umfang und Profil festlegen | SAP-Beratung mit Fachbereich | Migrationsprofil |
| Daten laden und prüfen | SAP-Beratung | Version und Befunde |
| Datenbestand freigeben | Eigentümer des Datenbestands | Zugriff für die Beteiligten |
| Befunde klären, Korrektur vorschlagen | Data Steward | Vorschlag mit Begründung |
| Vorschläge und Ausnahmen entscheiden | Fachprüfung | Freigabe, Ablehnung oder akzeptierte Abweichung |
| Bereinigte Version erstellen | Data Steward | neue Version |
| Erneut prüfen und bewerten | SAP-Beratung | aktueller Stand und Bericht |
| Ablauf nachvollziehen | Revision | Protokoll |

Wer einen Vorschlag erstellt hat, kann ihn nicht selbst freigeben.

## 4. Grundsätze

1. Regeln erkennen Fehler. Texte eines Sprachmodells erklären sie nur.
2. Nichts wird automatisch zusammengeführt oder gelöscht.
3. Ein hoher Score hebt einen blockierenden Befund nicht auf.
4. Eine Korrektur gilt erst als belegt, wenn die bereinigte Version erneut geprüft wurde.
5. Korrekturen werden im führenden System nachgezogen. Die Anwendung schreibt nicht nach SAP.

## 5. Voraussetzungen für einen Einsatz

- Regeln, Schweregrade, Pflichtfelder und Gewichte sind Vorschläge und müssen vereinbart werden.
- Zweck, Rechtsgrundlage und Löschfrist sind vor dem ersten echten Auszug zu klären.
- Eine Anbindung an SAP braucht eine freigegebene Schnittstelle, einen technischen Benutzer und einen eigenen Test. Bisher wurde die
  Anwendung mit keinem SAP-System verbunden.
