# SAP domain model

The application uses a small, simplified model of SAP Utilities (IS-U) master data plus the German market objects.
This page separates four layers that are easy to mix up. Sources were read in December 2026 and are listed at the end.

| Layer | Meaning here | Examples |
| --- | --- | --- |
| Standard SAP concept | documented by SAP | Geschäftspartner, Vertragskonto, Anlage, Zählpunkt (Point of Delivery) |
| German market concept | defined by Bundesnetzagentur and BDEW, not by SAP | Marktlokation, Messlokation, MaLo-ID |
| Application model | our simplified tables and field names | `contract_accounts.payment_terms`, `malo_key` |
| Customer configuration | differs per project | rule settings, migration profiles, mapping profiles, adapter configuration |

Field names of the application are **not** names of SAP tables, fields or migration objects.

## Entities and references

```mermaid
erDiagram
    BUSINESS_PARTNER ||--o{ CONTRACT_ACCOUNT : "partner_number"
    CONTRACT_ACCOUNT ||--o{ CONTRACT : "account_number"
    CONNECTION_OBJECT ||--o{ PREMISE : "connection_object_number"
    CONNECTION_OBJECT ||--o{ DEVICE_LOCATION : "connection_object_number"
    PREMISE ||--o{ INSTALLATION : "premise_number"
    INSTALLATION ||--o{ CONTRACT : "installation_number"
    INSTALLATION ||--o{ DEVICE : "installation_number"
    DEVICE_LOCATION ||--o{ DEVICE : "device_location_number"
    INSTALLATION ||--o{ POINT_OF_DELIVERY : "installation_number"
    POINT_OF_DELIVERY ||--o{ POD_ASSIGNMENT : "pod_key"
    MARKET_LOCATION ||--o{ POD_ASSIGNMENT : "market_object_key"
    METERING_LOCATION ||--o{ POD_ASSIGNMENT : "market_object_key"
    MARKET_LOCATION ||--o{ LOCATION_ASSIGNMENT : "malo_key"
    METERING_LOCATION ||--o{ LOCATION_ASSIGNMENT : "melo_key"
```

| Entity | German / English SAP or market term | What the sources say |
| --- | --- | --- |
| `business_partners` | Geschäftspartner / Business Partner | A contract account needs a partner in the contract partner role [S2] |
| `contract_accounts` | Vertragskonto / Contract Account | At least one partner per account; several contracts possible [S3] |
| `contracts` | Versorgungsvertrag / Utilities Contract | Links exactly one contract account with one installation, one division [S1] |
| `connection_objects` | Anschlussobjekt / Connection Object | Carries the address; contains premises and device locations [S5] |
| `premises` | Verbrauchsstelle / Premise | Belongs to a connection object; independent of the division [S6] |
| `installations` | Versorgungsanlage / Utility Installation | Division-specific; at most one contract at any one time [S4] |
| `device_locations` | Geräteplatz / Device Location | Lies in a connection object [S7] |
| `devices` | Gerät / Device | Identified by material plus serial number [S8] |
| `points_of_delivery` | Zählpunkt / Point of Delivery | Internal object and external ID are separate [S9] |
| `market_locations` | Marktlokation | Energy is either generated or consumed there; basis of supply and network billing [M1] |
| `metering_locations` | Messlokation | Location where energy is measured [M1] |

## Point of Delivery, Marktlokation and Messlokation are not the same

- The Point of Delivery is an SAP object. Marktlokation and Messlokation are terms of German market communication.
- SAP represents both market objects by Points of Delivery of different types and keeps their relation separately [S10].
- The application therefore stores two explicit assignment entities: `pod_assignments` (SAP object to market object) and
  `location_assignments` (Marktlokation to Messlokation).
- The relation between Marktlokation and Messlokation is **not** always 1:1. Official documents name 1:1, 1:n, n:1 and, for unmetered
  flat-rate supply (Pauschalanlage), a Marktlokation without a Messlokation [M1]. SAP also mentions complex n:m cases [S10].

## Identifiers

| Identifier | Rule in the application | Basis |
| --- | --- | --- |
| MaLo-ID | 11 digits, first digit 1-9, last digit is a check digit | BDEW guide [M2] |
| MeLo-ID | 33 characters | BNetzA message specification [M3] |

**MaLo-ID check digit.** The guide defines it on the first ten digits, counted from the left: add the digits in odd positions; add the digits
in even positions and multiply by two; add both results; the check digit is the difference to the next multiple of ten (ten becomes zero).
The guide's printed example `4137355924` gives 17 + 52 = 69 and therefore check digit 1. This is neither the Luhn nor the EAN algorithm.
A correct check digit shows only that the number is well formed. It does not prove that the ID was issued or belongs to this location, and
the first digit says nothing about Strom or Gas.

**MeLo-ID.** No check digit is described in the documents we read, so none is tested. The finer segment structure comes from older documents;
the current paid editions of VDE-AR-N 4400 and DVGW G 2000 were not available to us.

## Simplifications of this demo

| Topic | In reality | Here |
| --- | --- | --- |
| Partners per account | several possible, depending on the account category | exactly one reference |
| Partner roles | contract partner role is required | not modelled |
| Device and installation | n:m and time-dependent | one installation per device record |
| Device information record | device data without a device location exists | not modelled; the demo company operates its own meters |
| Point of Delivery | may belong to two installations | one installation per record |
| Time slices | many objects are kept historically | one validity period per record |
| Division | many division categories, customer-specific keys | `STROM` and `GAS` only |
| Generation, Tranche, Netzlokation | part of the market model | not modelled |
| Utilities sales contract | additional object in S/4HANA customer engagement | not modelled |

## Sources

SAP pages are from the S/4HANA 2025 FPS02 documentation unless noted.

- [S1] [Utilities Contract](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/ef69ce53118d4308e10000000a174cb4.html)
- [S2] [Business partner in the contract partner role](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/98e7c5536a51204be10000000a174cb4.html)
- [S3] [Link: contract account and business partner](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/35fcc5536a51204be10000000a174cb4.html)
- [S4] [Contracts (IS-U)](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/5a6dce53118d4308e10000000a174cb4.html)
- [S5] [Connection Object](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/f569ce53118d4308e10000000a174cb4.html)
- [S6] [Premise](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/fb69ce53118d4308e10000000a174cb4.html)
- [S7] [Device Location](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/fe69ce53118d4308e10000000a174cb4.html)
- [S8] [Device](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/2ac7fe29a0c94cdd88fb80c2cb9f7758/8990d0533f8e4308e10000000a174cb4.html)
- [S9] [Point of Delivery](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/e52c8ee6197147ec97dfc2eb8c46a3ad/076ace53118d4308e10000000a174cb4.html)
- [S10] [SAP on Marktlokation and Messlokation](https://help.sap.com/docs/SUPPORT_CONTENT/uindustry/3362182784.html)
- [M1] [Bundesnetzagentur, GPKE part 1 (BK6-24-174)](https://www.bundesnetzagentur.de/DE/Beschlusskammern/1_GZ/BK6-GZ/2024/BK6-24-174/Beschluss/BK6-24-174_GPKE_Teil1_Lesefassung.pdf)
- [M2] [BDEW, Identifikatoren in der Marktkommunikation, V1.3](https://bdew-codes.de/Content/Files/AWH_Identifikatoren-in-der-Marktkommunikation_Version.1.3.pdf)
- [M3] [Bundesnetzagentur, UTILMD MIG Strom S2.2](https://www.bundesnetzagentur.de/DE/Beschlusskammern/BK06/BK6_83_Zug_Mess/835_mitteilungen_datenformate/Mitteilung_56/Anlagen/UTILMD_MIG_Strom_S2_2_20260401.pdf)
- [M4] [BDEW, role model for market communication, V2.1](https://www.bdew.de/media/documents/2023-03-06-AWH-Rollenmodell_MaKo_V2.1_BcwsudV.pdf) (Netzbetreiber, Lieferant, Messstellenbetreiber)
