# SAP domain model

The application uses a small, simplified model of SAP Utilities (IS-U) master data plus the German market objects.
This page separates four layers that are easy to mix up. Sources were read in December 2026 and are listed at the end.
SAP itself divides IS-U master data into business master data (partner, contract account, contract) and technical master data (connection
object, premise, installation, device location, device, Point of Delivery) [S11]; the overview of S/4HANA Utilities names the same objects [S12].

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
| `contract_accounts` | Vertragskonto / Contract Account | At least one partner per account [S3]; a category is mandatory and controls how many partners and contracts are allowed [S13] |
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
- SAP represents both market objects by Points of Delivery of different types and keeps their relation separately. The installation is
  doubled as well, and the same device is assigned to both installations [S10].
- The application therefore stores two explicit assignment entities: `pod_assignments` (SAP object to market object) and
  `location_assignments` (Marktlokation to Messlokation).
- The relation between Marktlokation and Messlokation is **not** always 1:1. Official documents name 1:1, 1:n, n:1 and, for unmetered
  flat-rate supply (Pauschalanlage), a Marktlokation without a Messlokation [M1]. SAP also mentions complex n:m cases [S10].

## Identifiers

| Identifier | Rule in the application | Basis |
| --- | --- | --- |
| MaLo-ID | 11 digits, first digit 1-9, last digit is a check digit; used for one Marktlokation only | BDEW guide [M2, M5] |
| MeLo-ID | 33 characters | BNetzA message specification [M3] |

**MaLo-ID check digit.** The guide defines it on the first ten digits, counted from the left: add the digits in odd positions; add the digits
in even positions and multiply by two; add both results; the check digit is the difference to the next multiple of ten (ten becomes zero).
The guide's printed example `4137355924` gives 17 + 52 = 69 and therefore check digit 1. This is neither the Luhn nor the EAN algorithm.
A correct check digit shows only that the number is well formed. It does not prove that the ID was issued or belongs to this location, and
the first digit says nothing about Strom or Gas. It names the issuing body: 1-3 DVGW, 4-9 BDEW [M5].

**One ID, one Marktlokation.** The guide says that an ID is assigned once and permanently: it must not change while the Marktlokation exists,
not even when the network operator changes, and it cannot be assigned a second time [M5, chapters 3.1 and 3.2]. DQ-013 therefore reports a
repeated ID also when the periods do not overlap. If a source delivers time slices of one Marktlokation as separate records, the rule can be
limited to overlapping periods. The same number type also identifies Tranchen, which the application does not model.

**MeLo-ID.** No check digit is described in the documents we read, so none is tested. The finer segment structure comes from older documents;
the current paid editions of VDE-AR-N 4400 and DVGW G 2000 were not available to us.

## Simplifications of this demo

| Topic | In reality | Here |
| --- | --- | --- |
| Partners per account | several possible, depending on the account category | exactly one reference |
| Partner roles | contract partner role is required | not modelled |
| Device and installation | n:m and time-dependent | one installation per device record; a second assignment is a second record. DQ-011 accepts it if both name the same device location |
| Devices in stock | SAP creates a device at goods receipt, before installation [S8] | devices without location and installation are accepted (DQ-019) |
| Device information record | device data without a device location exists | not modelled; the demo company operates its own meters |
| Point of Delivery | SAP separates deregulation and technical Points of Delivery; one may belong to two installations, and an installation may have several [S9] | one kind, one installation per record |
| Device location | a premise can be allocated in addition to the connection object [S7] | connection object only |
| Connection, grid, service provider, services | part of the SAP master data [S11] | not modelled |
| Time slices | many objects are kept historically | one validity period per record |
| Division | electricity, gas, water, waste, district heating and customer-specific keys | `STROM` and `GAS` only |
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
- [S10] SAP support content, based on SAP ERP 6.x: [SAP on Marktlokation and Messlokation](https://help.sap.com/docs/SUPPORT_CONTENT/uindustry/3362182784.html)
- [S11] [Master Data (IS-U), SAP ERP 6.0 EHP7](https://help.sap.com/docs/SAP_ERP_SPV/8e415961dc3f4a2cbf7299eafe66eca9/e369ce53118d4308e10000000a174cb4.html)
- [S12] [SAP S/4HANA Utilities, overview, published under SAP ERP 6.0 EHP8](https://help.sap.com/docs/SAP_ERP/35e865264f0d401cb9f1757d04ccdf8c/266dce53118d4308e10000000a174cb4.html)
- [S13] [Contract Account Category, SAP ERP 6.0 EHP7](https://help.sap.com/docs/SAP_ERP_SPV/8e415961dc3f4a2cbf7299eafe66eca9/20fcc5536a51204be10000000a174cb4.html)
- [M1] [Bundesnetzagentur, GPKE part 1 (BK6-24-174)](https://www.bundesnetzagentur.de/DE/Beschlusskammern/1_GZ/BK6-GZ/2024/BK6-24-174/Beschluss/BK6-24-174_GPKE_Teil1_Lesefassung.pdf)
- [M2] [BDEW, Identifikatoren in der Marktkommunikation, V1.3](https://bdew-codes.de/Content/Files/AWH_Identifikatoren-in-der-Marktkommunikation_Version.1.3.pdf)
- [M3] [Bundesnetzagentur, UTILMD MIG Strom S2.2](https://www.bundesnetzagentur.de/DE/Beschlusskammern/BK06/BK6_83_Zug_Mess/835_mitteilungen_datenformate/Mitteilung_56/Anlagen/UTILMD_MIG_Strom_S2_2_20260401.pdf)
- [M4] [BDEW, role model for market communication, V2.1](https://www.bdew.de/media/documents/2023-03-06-AWH-Rollenmodell_MaKo_V2.1_BcwsudV.pdf) (Netzbetreiber, Lieferant, Messstellenbetreiber)
- [M5] [BDEW, Die neue Marktlokations-Identifikationsnummer, V1.0 of 28 April 2017, published by the Bundesnetzagentur](https://bundesnetzagentur.de/DE/Beschlusskammern/BK07/BK7_04_Erdgas/BK7_45_LieferW_Messw/452_Messw/4523_Anderes/Mitteilungen_zu_BK6_16_200_BK7_16_142/Mitteilung_Nr_2/Anlage_1_Anwendungshilfe_MaLo_ID.pdf?__blob=publicationFile&v=1)
