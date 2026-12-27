# SAP integration

**Status:** the application has never been connected to a real SAP system. It works with files, a built-in synthetic data set and a local mock
service. `S4HANAAdapter` is a configurable, read-only client that needs a customer-specific configuration before it does anything.

## Adapters

All sources implement `SAPDataSourceAdapter` (`backend/app/integrations/base.py`). The interface can only read.

| Adapter | Source | Use |
| --- | --- | --- |
| `LocalCSVAdapter`, `LocalJSONAdapter` | directory with exported files | extracts from a project share, scripts |
| synthetic adapter | generator in memory | "Synthetische Daten, fehlerfrei" and "Synthetische Daten mit Fehlern" in the import page |
| `MockSAPAdapter` | separate local service `mock-sap` | shows authentication, paging, retries and error handling over HTTP |
| `S4HANAAdapter` | customer system | off by default; no SAP path is built in |

The mock service uses paths such as `/mock/master-data/{entity}`. They are deliberately unlike SAP paths, because they are our invention.

## Standard API or customer-specific API

- **Standard API:** delivered, documented and versioned by SAP. Example: the OData service *Business Partner (A2X)*, technical name
  `API_BUSINESS_PARTNER` [1]. Whether it can be called depends on edition, release, activation and authorisations.
- **Custom API:** built or exposed by the customer. Names, fields and stability are agreed in the project.

Not every IS-U object is available through one common REST API. SAP's overview for providing utilities customer data lists SOAP services for
contract account, premise, contract and installation [2]. We found no documented OData API for the classic objects premise, device location,
device and Point of Delivery. That is the result of our search, not a statement by SAP, and we could not read the
[SAP Business Accelerator Hub](https://api.sap.com/) itself. Check the hub and your own system before planning an interface.

## Integration options for a project

| Option | Suitable when | Remember |
| --- | --- | --- |
| File extract (CSV, XLSX, JSON) | first assessment, no interface yet | agree on extraction rules and a safe transfer path |
| Released SAP API | object is covered and activated | read scope only, technical user, paging |
| Customer-specific read service | object is not covered | contract, versioning and owner in the customer team |
| Staging area of the project | extraction already exists | read from the staging area, not from SAP tables |

The application does not read or write SAP database tables directly and has no write operation towards SAP.

## Configuring `S4HANAAdapter`

1. Copy [`data/mapping_profiles/s4hana-adapter.example.json`](../data/mapping_profiles/s4hana-adapter.example.json) to a place outside Git.
2. Enter base URL, paths, parameters and field mapping that the SAP team has approved.
3. Set `S4HANA_CONFIG_PATH` and provide the token as `S4HANA_TOKEN`.
4. Test against a non-production system with synthetic or approved data first.

| Topic | Behaviour or requirement |
| --- | --- |
| Authentication | bearer token from the environment; never in the configuration file, database or log |
| TLS | `https` only, certificate verification cannot be switched off |
| Methods | `GET` only |
| Paging | parameters come from the configuration; page count and row count are limited |
| Timeouts | separate limits for connecting and reading |
| Rate limits | `429` and temporary server errors are retried a limited number of times; `Retry-After` is respected |
| Data mapping | explicit per field; unknown fields are ignored, missing key fields lead to rejected rows; a configured field that is missing on the whole first page stops the import; an entity without records keeps the state of the previous version |
| Errors | a failed fetch creates no import and no snapshot; messages contain no master data |

## Authorisations

- Use a dedicated technical user per system. No dialog user and no shared account.
- Grant display access only, limited to the required objects and organisational units.
- Separate development, quality and production credentials and rotate them.
- Agree on purpose, scope and deletion date before any personal data is extracted. See [privacy.md](privacy.md).

## Migration tools: what we do not claim

- SAP Learning names three routes to S/4HANA Utilities: system conversion, new implementation and selective data transition [3].
  The application does not recommend one.
- Objects in the SAP S/4HANA migration cockpit depend on release, scope and approach [4]. In SAP's public list for 2025 FPS02 we found
  objects for business partner (direct transfer only; for staging tables the list has customer and supplier), equipment and functional
  location (both approaches), but none for contract account, utilities contract, premise, utility installation or Point of Delivery. SAP describes connection object and device location as functional locations; whether the general object
  covers the utilities data is not stated there. Verify all of this in the target system.
- SAP describes the cockpit as a tool for the initial load of a new implementation, not for keeping systems in sync [6]. It offers two
  approaches: staging tables or direct transfer from certain SAP systems [7].
- For staging tables SAP recommends its XML templates [9]. Its CSV files must be UTF-8 **without** BOM and use technical field names [8]. Our CSV
  files have a BOM and names of this application, because they are meant for people and for Excel. Findings and mapping also have a notice
  in the first line; the data export has it in `HINWEIS.txt`. None of them can be uploaded there as they are.
- Transaction `EMIGALL` (IS Migration Workbench) is still referred to in the 2025 FPS02 documentation [5]. We found no official statement that it is the
  recommended tool.
- Exports are therefore marked "Prepared Data Quality Export — Not a Certified SAP Migration Template".

## Sources

Read in December 2026.

1. [SAP Help: Business Partner (A2X)](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/44e06f22436c43e582db6ccd5250e29b/85043858ea0f9244e10000000a4450e5.html)
2. [SAP Help: APIs for utilities customer data](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/9ec40bed5fe747239004dcac50e7fdf7/d6c7b6b600e344ffbbc2bcf3e1e858bd.html)
3. [SAP Learning: distinctive features of SAP S/4HANA Utilities](https://learning.sap.com/courses/discovering-business-processes-in-sap-s-4hana-utilities/determining-the-distinctive-features-of-sap-s-4hana-system-1)
4. [SAP Help: migration objects](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/29193bf0ebdd4583930b2176cb993268/8dd142b479f9481891fa8b3f86648df3.html)
5. [SAP Help: Migrating Payment Schemes, uses transaction EMIGALL](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/ed84b70c199d4470ae2e5ccb93b2e45b/1f7dce53118d4308e10000000a174cb4.html)
6. [SAP Help: Migrate Data Directly from SAP System](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/29193bf0ebdd4583930b2176cb993268/7a62b59726ce42e7a10770b06940f934.html)
7. [SAP Help: Migrate Your Data - Migration Cockpit](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/29193bf0ebdd4583930b2176cb993268/2f0dbe4111214bcf9b2d57eca26f0525.html)
8. [SAP Help: additional information about CSV template files](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/29193bf0ebdd4583930b2176cb993268/200f3fa84327400b8eb38385d4157f23.html)
9. [SAP Help: Downloading Template Files](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/29193bf0ebdd4583930b2176cb993268/e4a2e1ad9c9f4037acb9d3d8f9b32b98.html)
