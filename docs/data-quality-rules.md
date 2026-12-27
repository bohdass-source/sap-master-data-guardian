# Data quality rules

Generated from `backend/app/quality/registry.py` by `scripts/rules_doc.py`. Do not edit by hand.

Rules are deterministic. Severity, activation and configuration can be changed in *Einstellungen*.
Every change of severity or configuration creates a new rule version, and findings keep a reference to
the version that produced them. Severities are proposals of this project, not an SAP or regulatory
classification.


| Rule | Name | Category | Severity | Active |
| --- | --- | --- | --- | --- |
| DQ-001 | Pflichtangaben zum Geschäftspartner | Vollständigkeit | Hoch | yes |
| DQ-002 | Mögliche Dubletten bei Geschäftspartnern | Eindeutigkeit | Mittel | yes |
| DQ-003 | Vertragskonto: gültige Referenz auf Geschäftspartner | Referenzielle Integrität | Kritisch | yes |
| DQ-004 | Vertrag: gültige Referenz auf Vertragskonto | Referenzielle Integrität | Kritisch | yes |
| DQ-005 | Vertrag: gültige Referenz auf Anlage | Referenzielle Integrität | Kritisch | yes |
| DQ-006 | Vertragslaufzeit | Gültigkeit | Hoch | yes |
| DQ-007 | Überlappende Verträge je Anlage | Konsistenz | Hoch | yes |
| DQ-008 | Geräteplatz: gültige Referenz auf Anschlussobjekt | Referenzielle Integrität | Hoch | yes |
| DQ-009 | Verbrauchsstelle: gültige Referenz auf Anschlussobjekt | Referenzielle Integrität | Kritisch | yes |
| DQ-010 | Anlage: gültige Referenz auf Verbrauchsstelle | Referenzielle Integrität | Kritisch | yes |
| DQ-011 | Widersprüche bei Geräten | Konsistenz | Mittel | yes |
| DQ-012 | Format und Prüfziffer der Marktlokations-ID | Gültigkeit | Hoch | yes |
| DQ-013 | Eindeutige Marktlokations-ID | Eindeutigkeit | Hoch | yes |
| DQ-014 | Zuordnung von Markt- und Messlokationen | Vollständigkeit | Hoch | yes |
| DQ-015 | Widersprüchliche Sparten | Konsistenz | Hoch | yes |
| DQ-016 | Vollständige Adressen | Vollständigkeit | Mittel | yes |
| DQ-017 | Pflichtangaben zum Gerät | Vollständigkeit | Mittel | yes |
| DQ-018 | Gültigkeitszeiträume | Gültigkeit | Mittel | yes |
| DQ-019 | Verwaiste und isolierte Datensätze | Referenzielle Integrität | Hoch | yes |
| DQ-020 | Pflichtfelder des Migrationsprofils | Migrationsbereitschaft | Hoch | yes |
| DQ-021 | Aktualität der Datensätze | Aktualität | Niedrig | yes |

## DQ-001 Pflichtangaben zum Geschäftspartner

Prüft, ob Partnertyp und die dazu passenden Namensfelder gefüllt sind: Vor- und Nachname bei Personen, Organisationsname bei Organisationen. Fehlt der Partnertyp, wird nur dieser gemeldet. Die Adresse prüft DQ-016.

- **Datenobjekte:** Geschäftspartner
- **Vorgehen:** Fehlende Angaben anhand von Vertragsunterlagen ergänzen, nicht schätzen.

Default configuration:

```json
{
  "required_common": [
    "partner_type"
  ],
  "required_person": [
    "first_name",
    "last_name"
  ],
  "required_organization": [
    "organization_name"
  ]
}
```

## DQ-002 Mögliche Dubletten bei Geschäftspartnern

Sucht Geschäftspartner, die möglicherweise dieselbe Person oder Organisation beschreiben. Verlangt werden ein ähnlicher Name und zusätzlich dieselbe Adresse, E-Mail oder Telefonnummer. Der Wert ist eine Ähnlichkeit, keine Wahrscheinlichkeit. Die Entscheidung trifft immer ein Mensch.

- **Datenobjekte:** Geschäftspartner
- **Vorgehen:** Beide Datensätze vergleichen. Nur bei bestätigter Dublette zusammenführen, abhängige Vertragskonten vorher prüfen.

Default configuration:

```json
{
  "min_score": 75.0,
  "name_threshold": 85.0,
  "street_threshold": 85.0,
  "include_connection_objects": true,
  "min_address_score": 90.0,
  "max_block_size": 100,
  "max_pairs": 250000,
  "semantic_threshold": 85.0
}
```

## DQ-003 Vertragskonto: gültige Referenz auf Geschäftspartner

Prüft, ob das Feld „GP-Nummer“ gefüllt ist und auf einen Datensatz der Gruppe „Geschäftspartner“ in derselben Datenversion verweist.

- **Datenobjekte:** Vertragskonten
- **Vorgehen:** Richtigen Schlüssel (Geschäftspartner) ermitteln und eintragen oder den fehlenden Datensatz nachliefern. Bei Teilbeständen prüfen, ob die Gruppe vollständig exportiert wurde.

## DQ-004 Vertrag: gültige Referenz auf Vertragskonto

Prüft, ob das Feld „Vertragskontonummer“ gefüllt ist und auf einen Datensatz der Gruppe „Vertragskonten“ in derselben Datenversion verweist.

- **Datenobjekte:** Verträge
- **Vorgehen:** Richtigen Schlüssel (Vertragskonto) ermitteln und eintragen oder den fehlenden Datensatz nachliefern. Bei Teilbeständen prüfen, ob die Gruppe vollständig exportiert wurde.

## DQ-005 Vertrag: gültige Referenz auf Anlage

Prüft, ob das Feld „Anlagennummer“ gefüllt ist und auf einen Datensatz der Gruppe „Anlagen“ in derselben Datenversion verweist.

- **Datenobjekte:** Verträge
- **Vorgehen:** Richtigen Schlüssel (Anlage) ermitteln und eintragen oder den fehlenden Datensatz nachliefern. Bei Teilbeständen prüfen, ob die Gruppe vollständig exportiert wurde.

## DQ-006 Vertragslaufzeit

Prüft, ob der Vertragsbeginn gefüllt ist und das Ende nicht vor dem Beginn liegt. Ein leeres Ende bedeutet unbefristet.

- **Datenobjekte:** Verträge
- **Vorgehen:** Vertragsdaten anhand des Vertrags oder der letzten Abrechnung berichtigen.

## DQ-007 Überlappende Verträge je Anlage

Laut SAP-Hilfe kann es zu einer Anlage zu jedem Zeitpunkt nur einen Vertrag geben. Die Regel meldet jedes Paar von Verträgen derselben Anlage mit überlappender Laufzeit. Beide Grenztage zählen mit, ein leeres Ende bedeutet unbefristet. Gemeldet wird der Vertrag mit dem späteren Beginn. Typische Ursachen: Der alte Vertrag wurde bei Auszug oder Lieferantenwechsel nicht beendet, oder ein Vertrag wurde doppelt angelegt. Endet ein Vertrag im Quellsystem am Tag des Folgevertrags, erlaubt „allow_same_day_change“ diesen gemeinsamen Tag.

- **Datenobjekte:** Verträge
- **Vorgehen:** Prüfen, welcher Vertrag gilt, und den anderen beenden oder den Beginn berichtigen.

Default configuration:

```json
{
  "allow_same_day_change": false
}
```

## DQ-008 Geräteplatz: gültige Referenz auf Anschlussobjekt

Prüft, ob das Feld „Anschlussobjektnummer“ gefüllt ist und auf einen Datensatz der Gruppe „Anschlussobjekte“ in derselben Datenversion verweist.

- **Datenobjekte:** Geräteplätze
- **Vorgehen:** Richtigen Schlüssel (Anschlussobjekt) ermitteln und eintragen oder den fehlenden Datensatz nachliefern. Bei Teilbeständen prüfen, ob die Gruppe vollständig exportiert wurde.

## DQ-009 Verbrauchsstelle: gültige Referenz auf Anschlussobjekt

Prüft, ob das Feld „Anschlussobjektnummer“ gefüllt ist und auf einen Datensatz der Gruppe „Anschlussobjekte“ in derselben Datenversion verweist.

- **Datenobjekte:** Verbrauchsstellen
- **Vorgehen:** Richtigen Schlüssel (Anschlussobjekt) ermitteln und eintragen oder den fehlenden Datensatz nachliefern. Bei Teilbeständen prüfen, ob die Gruppe vollständig exportiert wurde.

## DQ-010 Anlage: gültige Referenz auf Verbrauchsstelle

Prüft, ob das Feld „Verbrauchsstellennummer“ gefüllt ist und auf einen Datensatz der Gruppe „Verbrauchsstellen“ in derselben Datenversion verweist.

- **Datenobjekte:** Anlagen
- **Vorgehen:** Richtigen Schlüssel (Verbrauchsstelle) ermitteln und eintragen oder den fehlenden Datensatz nachliefern. Bei Teilbeständen prüfen, ob die Gruppe vollständig exportiert wurde.

## DQ-011 Widersprüche bei Geräten

Meldet Geräte, deren Kombination aus Serialnummer und Gerätetyp im selben Zeitraum mehrfach vorkommt, und Geräte, deren Geräteplatz zu einem anderen Anschlussobjekt gehört als ihre Anlage. Datensätze am selben Geräteplatz mit verschiedenen Anlagen gelten als ein Gerät, das mehreren Anlagen zugeordnet ist, und werden nicht gemeldet. Alle Teile sind einzeln einstellbar.

- **Datenobjekte:** Geräte / Zähler
- **Vorgehen:** Geräteeinbau vor Ort oder anhand des Einbaubelegs prüfen und Serialnummer oder Geräteplatz berichtigen.

Default configuration:

```json
{
  "check_serial_reuse": true,
  "ignore_same_location": true,
  "check_location_match": true
}
```

## DQ-012 Format und Prüfziffer der Marktlokations-ID

Prüft, ob die Marktlokations-ID gefüllt ist, aus genau 11 Ziffern besteht, nicht mit 0 beginnt und eine richtige Prüfziffer hat (Verfahren nach BDEW-Anwendungshilfe). Die Regel sagt nichts darüber, ob die ID tatsächlich vergeben wurde.

- **Datenobjekte:** Marktlokationen
- **Vorgehen:** ID aus der Marktkommunikation oder beim Netzbetreiber ermitteln. Keine ID selbst bilden.

Default configuration:

```json
{
  "verify_check_digit": true
}
```

## DQ-013 Eindeutige Marktlokations-ID

Meldet Marktlokationen, deren formal gültige Marktlokations-ID bei mehreren Datensätzen vorkommt. Eine ID wird nur einmal und dauerhaft vergeben, deshalb zählen auch getrennte Zeiträume. Führt der Bestand Zeitscheiben derselben Marktlokation als eigene Datensätze, lässt sich die Prüfung auf überlappende Gültigkeit beschränken. Der Datensatz mit dem kleinsten Schlüssel wird nicht gemeldet; das ist keine Aussage darüber, welcher Datensatz richtig ist.

- **Datenobjekte:** Marktlokationen
- **Vorgehen:** Richtige Zuordnung der ID mit dem Netzbetreiber klären und die übrigen Datensätze berichtigen.

Default configuration:

```json
{
  "scope": "dataset",
  "only_overlapping_validity": false
}
```

## DQ-014 Zuordnung von Markt- und Messlokationen

Meldet Marktlokationen ohne Messlokation und Messlokationen ohne Marktlokation. Mehrere Zuordnungen je Lokation sind zulässig, ein 1:1-Verhältnis wird nicht erwartet. Pauschalanlagen ohne Messung haben zu Recht keine Messlokation; dafür lässt sich jede Richtung einzeln abschalten.

- **Datenobjekte:** Marktlokationen, Messlokationen
- **Vorgehen:** Zuordnung mit Netzbetreiber oder Messstellenbetreiber klären und ergänzen. Bei Anlagen ohne Messung den Befund begründet ausnehmen.

Default configuration:

```json
{
  "require_melo_for_malo": true,
  "require_malo_for_melo": true
}
```

## DQ-015 Widersprüchliche Sparten

Vergleicht die Sparte (Strom oder Gas) von Verträgen, Geräten und Zählpunkten mit der Sparte ihrer Anlage sowie die Sparten der beiden Seiten jeder Zuordnung. Leere Sparten werden nicht verglichen.

- **Datenobjekte:** Verträge, Geräte / Zähler, Zählpunkte (SAP Point of Delivery), MaLo/MeLo-Zuordnungen, Zählpunkt/Markt-Zuordnungen
- **Vorgehen:** Klären, ob die Sparte oder die Zuordnung falsch ist, und den Fehler dort beheben.

## DQ-016 Vollständige Adressen

Prüft bei Anschlussobjekten und Geschäftspartnern Straße, Hausnummer, Postleitzahl und Ort: leere Felder, Platzhalter in Straße oder Ort sowie deutsche Postleitzahlen, die nicht aus fünf Ziffern bestehen. Ein leeres Land gilt als Deutschland.

- **Datenobjekte:** Anschlussobjekte, Geschäftspartner
- **Vorgehen:** Adresse mit einer verlässlichen Quelle abgleichen und vervollständigen.

Default configuration:

```json
{
  "placeholders": [
    "unbekannt",
    "keine angabe",
    "k.a.",
    "n/a",
    "xxx",
    "test",
    "dummy",
    "-"
  ]
}
```

## DQ-017 Pflichtangaben zum Gerät

Prüft, ob Serialnummer, Gerätetyp, Hersteller und Anzahl der Zählwerke gefüllt sind. Die Liste der Felder ist konfigurierbar.

- **Datenobjekte:** Geräte / Zähler
- **Vorgehen:** Angaben vom Typenschild oder aus den Lieferdaten des Geräts übernehmen.

Default configuration:

```json
{
  "required_fields": [
    "serial_number",
    "device_type",
    "manufacturer",
    "register_count"
  ]
}
```

## DQ-018 Gültigkeitszeiträume

Meldet Datensätze, deren Gültigkeit vor ihrem Beginn endet. Meldet außerdem Verträge, die außerhalb der Gültigkeit ihrer Anlage liegen, und Zuordnungen, die außerhalb der Gültigkeit ihrer Markt- oder Messlokation liegen. Ein leeres Ende bedeutet unbefristet.

- **Datenobjekte:** Verträge, Anlagen, Geräte / Zähler, Zählpunkte (SAP Point of Delivery), Marktlokationen, Messlokationen, MaLo/MeLo-Zuordnungen, Zählpunkt/Markt-Zuordnungen
- **Vorgehen:** Prüfen, welcher der beiden Zeiträume falsch ist, und diesen berichtigen.

## DQ-019 Verwaiste und isolierte Datensätze

Meldet leere oder nicht auflösbare Referenzen von Geräten, Zählpunkten und Zuordnungen, die keine andere Regel prüft. Geräte ohne Geräteplatz und ohne Anlage gelten als nicht eingebaut und werden nicht gemeldet; das ist einstellbar. Meldet außerdem isolierte Datensätze, auf die kein abhängiger Datensatz verweist, zum Beispiel Geschäftspartner ohne Vertragskonto. Welche Gruppen auf Isolation geprüft werden, ist konfigurierbar.

- **Datenobjekte:** Geschäftspartner, Vertragskonten, Anschlussobjekte, Verbrauchsstellen, Geräte / Zähler, Zählpunkte (SAP Point of Delivery), MaLo/MeLo-Zuordnungen, Zählpunkt/Markt-Zuordnungen
- **Vorgehen:** Richtigen Schlüssel ermitteln und eintragen oder den fehlenden Datensatz nachliefern.

Default configuration:

```json
{
  "isolated": [
    "business_partners",
    "contract_accounts",
    "connection_objects",
    "premises",
    "points_of_delivery"
  ],
  "allow_uninstalled_devices": true
}
```

## DQ-020 Pflichtfelder des Migrationsprofils

Meldet leere Felder, die das gewählte Migrationsprofil verlangt und die keine andere Regel prüft. Referenzfelder, Namen, Adressen, Gerätedaten, Vertragsbeginn und Marktlokations-ID werden von ihren eigenen Regeln gemeldet und hier nicht doppelt aufgeführt.

- **Datenobjekte:** alle
- **Vorgehen:** Wert fachlich klären und ergänzen oder im Profil begründet auf das Pflichtfeld verzichten.

## DQ-021 Aktualität der Datensätze

Meldet Datensätze, deren letzte Änderung leer ist oder am Stichtag länger zurückliegt, als das Migrationsprofil erlaubt. Ohne Grenze im Profil prüft die Regel nichts.

- **Datenobjekte:** Geschäftspartner, Vertragskonten, Anschlussobjekte, Verbrauchsstellen, Anlagen, Verträge, Geräteplätze, Geräte / Zähler, Zählpunkte (SAP Point of Delivery), Marktlokationen, Messlokationen
- **Vorgehen:** Stichprobe mit der Fachabteilung abgleichen und die Aktualität bestätigen.
