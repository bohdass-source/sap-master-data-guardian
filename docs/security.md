# Security

What is implemented, what is not, and what an operator has to add. No external audit or penetration test was carried out.

## Threats considered

| Threat | Measure | Where |
| --- | --- | --- |
| Stolen database exposes logins | Argon2id password hashes; only a hash of the session token is stored | `core/security.py` |
| Cross-site request forgery | `SameSite=Lax` cookie, CSRF token derived from the session; `Origin` is checked at login and for every change when the browser sends it | `api/deps.py` |
| Script reads the session | `HttpOnly` cookie, Content Security Policy with nonce | `api/auth.py`, `frontend/src/proxy.ts` |
| Guessing passwords | same answer and similar duration for all failures, lock after 5 failures for 15 minutes | `services/auth.py` |
| Access to foreign data | every object is resolved through `repositories/access.py`; unknown and forbidden both answer 404 | `repositories/access.py` |
| Actions beyond the role | permission check on every route, tested against a hand-written matrix | `domain/permissions.py`, `tests/security` |
| One person changes data alone | the author of a correction proposal cannot approve it | `services/corrections.py` |
| Malicious upload | allow-list of types, content check, limits for size, rows, columns, cells per import and unpacked size, no macros, no encrypted files | `services/file_parsing.py` |
| Memory exhaustion by JSON | request bodies are limited to 1 MB, except for the upload route | `core/middleware.py` |
| Unmasking through the column mapping | without `pii:read`, a column with personal data or with an unknown name of somebody else's file cannot be mapped to an unprotected field; unknown column names are hidden, because a file without a header line shows a person there | `services/imports.py` |
| Personal data in the wrong column of a faulty file | without `pii:read`, a cell that does not fit its field is masked; a wrong value that fits the field, for example a name in the column for the city, cannot be recognised | `services/imports.py` |
| Redirect to a foreign page after login | only paths of the application are accepted as return target | `features/session/unauthorized.ts` |
| Formula injection | cells and column names that a spreadsheet would run get a leading apostrophe | `services/csv_safety.py` |
| Script in a report | HTML reports are escaped and always delivered as a download | `services/reports.py` |
| Changing history | database triggers reject updates of snapshots, audit events and review decisions | migration `0001` |
| Instructions hidden in imported data | values of personal fields and free text are not sent to a model, only facts of the finding; output must match a schema and cite known facts; the model has no tools | `ai/facts.py`, `ai/providers.py` |
| Data sent to an external model | off by default, second switch needed, business keys replaced by placeholders | `services/ai_assistant.py` |
| Master data in logs | SQL parameters hidden, failure logs without exception messages | `core/db.py`, `workers` |

## Roles

| Permission | Admin, SAP consultant | Data steward | Reviewer | Auditor | Employee |
| --- | :-: | :-: | :-: | :-: | :-: |
| Data sets that are visible | all | own and shared | own and shared | all | shared |
| See personal data unmasked | yes | yes | yes | – | – |
| Import data | yes | yes | – | – | – |
| Start assessments, edit profiles and mappings | yes | – | – | – | – |
| Edit issues | yes | yes | yes | – | – |
| Decide on issues and proposals | yes | – | yes | – | – |
| Propose changes of any record, apply corrections | yes | yes | – | – | – |
| Review duplicates | yes | yes | yes | – | – |
| Create reports, use the assistant | yes | yes | yes | – | – |
| Read reports | yes | yes | yes | yes | yes |
| Read the complete audit log | yes | – | – | yes | – |
| Rules, users, deletion | yes | – | – | – | – |
| Share a data set | yes | own | – | – | – |

SAP consultants have the same permissions as administrators. This is a decision for this application; an organisation that separates
project work from user management should reduce the role in `domain/permissions.py`. Four eyes apply to every role: the author of a proposal
never approves it. An administrator can create a second account, so the audit log remains the control for that role.

## Deployment

- Compose publishes only the frontend and the API, both on `127.0.0.1`. PostgreSQL and Redis are on an internal network without internet
  access. Containers run without root, without Linux capabilities and, for the backend, with a read-only file system.
- `ENVIRONMENT=production` refuses to start with a weak or default `SECRET_KEY`, with `COOKIE_SECURE=false`, with demo settings or while
  demo users are active. `python -m app.cli disable-demo-users` deactivates them.
- Secrets come from environment variables. `.env` is ignored by Git; `.env.example` contains placeholders only.

## Known gaps

- No rate limit per IP address. Anyone can lock a known account for 15 minutes by sending wrong passwords. Add a limit in the proxy.
- No multi-factor login and no single sign-on.
- No TLS termination in the Compose file. Put a reverse proxy with HTTPS in front.
- Database and reports are not encrypted by the application. Use disk and backup encryption.
- Triggers protect against mistakes in the application, not against a database administrator.
- Duplicate comparison shows personal data to authorised roles without an audit event; only the record browser logs unmasked access.
- Whoever may read personal data can map a column to an unprotected field and thereby show it to others. This is a decision of that person.
- Reasons and comments are free text and cannot be masked. The forms ask people not to enter personal data.
- PostgreSQL may name a key value in the text of a constraint error.
- Redis has no password. It is reachable only inside the internal Compose network.
