# Benutzerhandbuch

Für Personen, die mit der Oberfläche arbeiten. Start und Betrieb beschreibt die [README](../../README.md).

## 1. Anmelden

Öffnen Sie <http://localhost:3000> und melden Sie sich an. In der lokalen Demo heißen die Konten `admin`, `consultant`, `steward`,
`reviewer`, `auditor` und `employee`. Das Kennwort steht als `DEMO_PASSWORD` in Ihrer Datei `.env`. Nach fünf falschen Versuchen ist ein Konto
15 Minuten gesperrt.

Oben wählen Sie den **Datenbestand**. Alle Seiten beziehen sich auf diese Auswahl.

## 2. Wer darf was?

| Aufgabe | Administration, SAP-Beratung | Data Steward | Fachprüfung | Revision | Mitarbeiter (Lesezugriff) |
| --- | :-: | :-: | :-: | :-: | :-: |
| Freigegebene Datenbestände, Befunde und Berichte ansehen | ja | ja | ja | ja | ja |
| Alle Datenbestände sehen, auch ohne Freigabe | ja | – | – | ja | – |
| Personenbezogene Daten einblenden | ja | ja | ja | – | – |
| Daten importieren | ja | ja | – | – | – |
| Datensätze ändern, Korrektur vorschlagen, bereinigte Version erstellen | ja | ja | – | – | – |
| Vorschläge und Befunde entscheiden | ja | – | ja | – | – |
| Dubletten entscheiden | ja | ja | ja | – | – |
| Befunde kommentieren und zuweisen, Berichte erstellen, KI-Assistent | ja | ja | ja | – | – |
| Prüfung starten, Profil und Mapping ändern | ja | – | – | – | – |
| Benutzer und Regeln verwalten, Datenbestand löschen | ja | – | – | – | – |
| Protokoll aller Benutzer lesen | ja | – | – | ja | – |

Administration und SAP-Beratung haben dieselben Rechte. Für alle gilt das Vier-Augen-Prinzip: Niemand gibt den eigenen Vorschlag frei.

Fehlt ein Knopf, hat Ihre Rolle das Recht nicht. Den Zugriff auf einen Datenbestand vergibt unter **Datensätze → Zugriff verwalten**, wer
ihn importiert hat, die SAP-Beratung oder die Administration.

## 3. Daten importieren

1. Öffnen Sie **Datenimport** und wählen Sie einen neuen oder vorhandenen Datenbestand.
2. Laden Sie CSV-, XLSX- oder JSON-Dateien hoch, oder wählen Sie unter **Ohne Datei laden** eine Beispielquelle.
3. Klicken Sie auf **Dateien prüfen**. Sie sehen je Datei gültige und abgelehnte Zeilen.
4. Stimmt eine Spalte nicht, ändern Sie die Zuordnung. Danach wird die Datei erneut geprüft. Darf Ihre Rolle keine personenbezogenen
   Daten sehen, können Sie solche Spalten nur geschützten Feldern zuordnen.
5. Klicken Sie auf **Import übernehmen**. Sind Zeilen abgelehnt, müssen Sie bestätigen, dass nur die gültigen übernommen werden.

Laden Sie später nur einzelne Gruppen nach, bleiben die übrigen Gruppen der letzten Version erhalten. Eine nachgeladene Gruppe wird
vollständig ersetzt. Liefert ein angebundenes System zu einer Gruppe keine Datensätze, bleibt der bisherige Stand dieser Gruppe erhalten.

## 4. Prüfen

Klicken Sie auf **Neue Prüfung**, wählen Sie Version, Migrationsprofil und Stichtag. Für den mitgelieferten Testbestand ist der
01.01.2026 der passende Stichtag. Die Übersicht meldet **Datenqualitätsprüfung abgeschlossen**, sobald das Ergebnis vorliegt.

Unter **Datenqualität** filtern Sie Befunde nach Regel, Schweregrad, Objekttyp und Status. Weitere Reiter zeigen Regeln, Kategorien,
Objekttypen und frühere Prüfläufe.

## 5. Dubletten entscheiden

1. Öffnen Sie **Dublettenprüfung** und wählen Sie links ein Paar.
2. Vergleichen Sie beide Datensätze Feld für Feld. Die Zahl ist eine Ähnlichkeit, keine Wahrscheinlichkeit.
3. Nehmen Sie das Paar in Prüfung und entscheiden Sie: **Als Dublette bestätigen** oder **Als keine Dublette einstufen**.

Zusammengeführt wird nichts. Das geschieht im führenden System.

## 6. Befunde bearbeiten

1. Öffnen Sie **Fehlerbearbeitung** und wählen Sie einen Befund.
2. Lesen Sie Nachweis und Hinweise zur Regel. Weisen Sie den Befund bei Bedarf zu.
3. Klicken Sie auf **Korrektur vorschlagen**, wählen Sie das Feld, geben Sie den neuen Wert und eine Begründung ein.
4. Eine andere Person mit dem Recht zur Entscheidung gibt den Vorschlag frei oder lehnt ihn ab.
5. Klicken Sie auf **Bereinigte Version erstellen**. Alle freigegebenen Vorschläge fließen in eine neue Version ein.
6. Lassen Sie die neue Version prüfen. Erst dann ist belegt, dass der Fehler behoben ist.

Ist etwas kein Fehler oder wird bewusst hingenommen, entscheidet die Fachprüfung **Als kein Fehler einstufen** oder
**Abweichung akzeptieren**. Gibt es schon einen Vorschlag, muss zuerst über ihn entschieden werden.

### Einen beliebigen Datensatz ändern

1. Öffnen Sie **Datensätze** und wählen Sie die neueste Version und den Objekttyp.
2. Klicken Sie in der Zeile auf **Ändern**, wählen Sie das Feld, geben Sie den neuen Wert und eine Begründung ein.
3. Eine andere Person gibt die Änderung unter **Fehlerbearbeitung → Änderungsvorschläge** frei. Dort stehen auch die Vorschläge zu
   Befunden. Eine Freigabe ohne Befund lässt sich zurücknehmen, solange die Version noch nicht erstellt ist.
4. **Bereinigte Version erstellen** übernimmt alle freigegebenen Vorschläge. Die bisherige Version bleibt unverändert wählbar.

Der Schlüssel eines Datensatzes ist nicht änderbar. Neue Datensätze kommen über einen Import. Ein Verweis, zum Beispiel auf einen
Geschäftspartner, muss auf einen vorhandenen Datensatz zeigen.

## 7. Migrationsbereitschaft

Die Seite zeigt den Stand **Bei Prüfung** und **Nach Review**. Unter **Gründe für die Bewertung** steht, was eine Freigabe verhindert. Ein
hoher Score allein genügt nicht. **Bereit für technische Prüfung** bedeutet, dass Fachleute weitermachen können. Es ist keine Zusage,
dass eine Migration gelingt.

## 8. KI-Assistent

Der Assistent erläutert einen Befund, entwirft einen Tickettext oder fasst eine Prüfung zusammen. Er zeigt die verwendeten Fakten und das
Verfahren. Ohne besondere Einstellung arbeiten feste Vorlagen ohne Sprachmodell. Prüfen Sie jeden Text, bevor Sie ihn verwenden, und geben
Sie in Fragen keine personenbezogenen Daten ein.

## 9. Berichte

Unter **Berichte** wählen Sie Art und Format. Personenbezogene Felder sind maskiert, außer Sie dürfen sie sehen und wählen sie bewusst aus.
Der Datenexport ist keine zertifizierte SAP-Vorlage.

## 10. Häufige Fragen

| Frage | Antwort |
| --- | --- |
| Die Prüfung bleibt „In Warteschlange“. | Der Worker läuft nicht. Bitte die Administration informieren. |
| Der Import meldet einen Dateifehler. | Die Meldung nennt die Ursache, zum Beispiel doppelte Spalten, Makros oder ein leeres Blatt. |
| Ein Vorschlag lässt sich nicht freigeben. | Sie haben ihn selbst erstellt, oder es gibt inzwischen eine neuere Version. |
| Ein Datenbestand fehlt in der Auswahl. | Er wurde gelöscht, oder Ihnen fehlt der Zugriff. |
| Der Knopf **Ändern** fehlt. | Ihre Rolle darf nichts ändern, oder es ist eine ältere Version gewählt. |
