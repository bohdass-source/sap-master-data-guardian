# Lastenheft

**Projekt:** SAP Master Data Guardian, Version 0.1.0
**Auftraggeberin (fiktiv):** Nordlicht Energie Demo GmbH

Dieses Dokument beschreibt, was fachlich gebraucht wird. Wie es umgesetzt ist, steht im [Pflichtenheft](Pflichtenheft.md). Unternehmen und
Daten sind erfunden.

## 1. Ausgangslage und Ziel

Die Nordlicht Energie Demo GmbH plant, Stammdaten aus einem bestehenden IS-U-System in eine neue Umgebung zu übernehmen. Vorher soll
nachvollziehbar feststehen, welche Datensätze fehlerhaft sind, wer sie bereinigt und ob die Voraussetzungen des gewählten Migrationsprofils
erfüllt sind. Einzelheiten zur Ausgangslage enthält die [Ist-Analyse](Ist-Analyse.md).

## 2. Beteiligte

| Rolle | Interesse |
| --- | --- |
| SAP-Beratung | Bestand laden, prüfen, Umfang und Mapping festlegen; alle Rechte der Administration |
| Datenverantwortung (Data Steward) | Fehler klären und Korrekturen vorschlagen |
| Prüfung (Reviewer) | Korrekturen und Ausnahmen entscheiden |
| Revision | Ergebnisse und Protokoll einsehen, nichts verändern |
| Administration | Benutzer, Regeln und Löschung verwalten |
| Mitarbeiter | Freigegebene Bestände und Ergebnisse ansehen, nichts verändern |

## 3. Funktionale Anforderungen

| Nr. | Anforderung | Priorität |
| --- | --- | --- |
| LH-01 | Stammdaten aus CSV-, XLSX- und JSON-Dateien laden | Muss |
| LH-02 | Fehlerhafte Zeilen vor der Übernahme zeigen und als Datei ausgeben | Muss |
| LH-03 | Originaldaten unverändert aufbewahren | Muss |
| LH-04 | Vollständigkeit, Gültigkeit, Eindeutigkeit, Beziehungen und Konsistenz nach festen Regeln prüfen | Muss |
| LH-05 | Zu jedem Befund Regel, Datensatz, Nachweis und Vorgehen nennen | Muss |
| LH-06 | Mögliche Dubletten mit Begründung zeigen, aber nie automatisch zusammenführen | Muss |
| LH-07 | Befunde zuweisen, kommentieren, entscheiden und protokollieren | Muss |
| LH-08 | Korrekturen nur nach Freigabe durch eine zweite Person übernehmen | Muss |
| LH-09 | Migrationsbereitschaft nach einem anpassbaren Profil bewerten und begründen | Muss |
| LH-10 | Berichte und bereinigte Daten als CSV, XLSX und JSON ausgeben | Muss |
| LH-11 | Befunde in verständlichem Deutsch erläutern, ohne dass ein Sprachmodell Befunde erzeugt oder ändert | Soll |
| LH-12 | Marktlokation, Messlokation und Zählpunkt getrennt führen und ihre Zuordnung prüfen | Muss |
| LH-13 | Eine lesende Anbindung an eine Schnittstelle vorbereiten | Kann |
| LH-14 | Jeden Datensatz auch ohne Befund ändern, mit Freigabe durch eine zweite Person | Muss |

## 4. Nichtfunktionale Anforderungen

| Nr. | Anforderung |
| --- | --- |
| LH-20 | Oberfläche auf Deutsch, Datumsformat TT.MM.JJJJ, Zeitzone Europe/Berlin |
| LH-21 | Bedienbar mit Tastatur, am Bildschirm und am Smartphone |
| LH-22 | Zugriff nach Rollen, durchgesetzt auf dem Server |
| LH-23 | Personenbezogene Daten standardmäßig maskiert |
| LH-24 | Betrieb ohne kostenpflichtige Dienste und ohne Internetverbindung möglich |
| LH-25 | Gleiche Daten, Regeln und Stichtag ergeben das gleiche Ergebnis |

## 5. Abgrenzung

Nicht Teil des Projekts sind:

- Schreiben in ein SAP-System oder in SAP-Datenbanktabellen
- Ausführung der Migration, Umrechnung in Zielstrukturen und Ladeprogramme
- Freigabe eines Zielsystems oder eine Zertifizierung
- Marktkommunikation, Abrechnung und Messwerte
- rechtliche Bewertung der Datenverarbeitung

## 6. Abnahmekriterien

1. Im synthetischen Testbestand werden alle im Manifest erwarteten Befunde gefunden und keine weiteren.
2. Der fehlerfreie Testbestand ergibt keinen Befund.
3. Der Ablauf vom Import bis zum Bericht funktioniert in der Oberfläche mit getrennten Rollen.
4. Fremde Datenbestände sind weder lesbar noch als vorhanden erkennbar.
