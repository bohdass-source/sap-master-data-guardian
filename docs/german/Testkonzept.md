# Testkonzept

## 1. Ziel

Die Tests sollen zeigen, dass Fehler gefunden, richtige Daten nicht beanstandet und Rechte durchgesetzt werden. Ergebnisse stehen in
diesem Dokument nur, wenn der Lauf wirklich stattgefunden hat.

## 2. Teststufen

| Stufe | Gegenstand | Werkzeug | Ort |
| --- | --- | --- | --- |
| Komponententest | Regeln, Normalisierung, Score, Parser, Rechte | pytest | `backend/tests/unit` |
| Integrationstest | API, Datenbank, Transaktionen, Berichte | pytest mit PostgreSQL | `backend/tests/integration` |
| Sicherheitstest | Trennung der Benutzer, CSRF, Rechte je Route, Dateien | pytest | `backend/tests/security` |
| Vergleich mit dem Manifest | alle Befunde des Testbestands | pytest, `scripts/seed_demo.py` | `test_golden.py` |
| Systemtest | Ablauf im Browser mit getrennten Rollen, Barrierefreiheit | Playwright, axe | `frontend/tests/e2e` |
| Statische Prüfung | Stil, Typen, Migrationen | Ruff, mypy, ESLint, tsc, Alembic | CI-Datei |

## 3. Testdaten

Der Generator erzeugt mit festem Startwert einen fehlerfreien Bestand und baut danach Fehler ein. Für jeden Fehler schreibt er den
erwarteten Befund in `data/expected_findings/manifest.json`. Er verwendet den Code der Regeln nicht. Stimmen beide überein, haben zwei
getrennte Umsetzungen dasselbe Ergebnis geliefert.

Geprüft wird in beide Richtungen: Es darf kein erwarteter Befund fehlen und kein zusätzlicher erscheinen. Ungewöhnliche, aber richtige
Fälle sind als Kontrollen enthalten, zum Beispiel ein wieder eingebautes Gerät. Echte personenbezogene Daten sind in keinem Test erlaubt.

## 4. Testfälle je Regel

Jede Regel hat mindestens einen Fall mit Befund, einen ohne Befund und einen Grenzfall. Beispiele:

| Regel | Befund | Kein Befund | Grenzfall |
| --- | --- | --- | --- |
| DQ-007 | zwei Verträge mit gemeinsamem Zeitraum | Folgevertrag am nächsten Tag | gleicher Tag als Ende und Beginn |
| DQ-012 | falsche Prüfziffer | veröffentlichtes Beispiel `41373559241` | Prüfziffer 0 |
| DQ-013 | gleiche ID bei zwei Marktlokationen, auch in getrennten Zeiträumen | verschiedene IDs | Zeitscheiben, wenn die Einstellung sie erlaubt |

## 5. Systemtest

| Schritt | Rolle | Erwartung |
| --- | --- | --- |
| Dateien laden und übernehmen | SAP-Beratung | Version 1 |
| Prüfung starten | SAP-Beratung | „Datenqualitätsprüfung abgeschlossen“ |
| Dublette entscheiden | Data Steward | Status geändert, nichts zusammengeführt |
| Korrektur vorschlagen | Data Steward | eigene Freigabe wird nicht angeboten |
| Korrektur freigeben | Fachprüfung | Vorschlag freigegeben |
| Datensatz ohne Befund ändern und freigeben | Data Steward, Fachprüfung | neuer Wert nur in der neuen Version |
| Bereinigte Version erstellen und prüfen | Data Steward, SAP-Beratung | Befund ist verschwunden |
| Freigegebenen Bestand ansehen | Mitarbeiter | kein Knopf zum Ändern, Löschen oder Erstellen |
| Bericht herunterladen | SAP-Beratung | Datei vorhanden |

## 6. Abnahme

Alle Stufen müssen ohne Fehler laufen. Der aktuelle Stand mit Datum und Zahlen steht in
[implementation-status.md](../implementation-status.md).

## 7. Grenzen

- Kein Test gegen ein SAP-System; der S/4HANA-Adapter wurde nur mit nachgestellten Antworten geprüft.
- OpenAI wurde nicht aufgerufen, der semantische Vergleich nicht mit einem echten Modell erprobt.
- Kein Last- und kein Penetrationstest.
- Synthetische Daten zeigen, dass die Regeln wie beschrieben arbeiten. Sie zeigen nicht, wie gut die Regeln zu einem echten Bestand passen.
