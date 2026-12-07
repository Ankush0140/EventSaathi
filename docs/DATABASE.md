# EventSaathi Phase 1 database

Schema version 1 is the event ownership foundation. Phase 1 still exposes a single legacy event through the Round 2 UI and API.

| Table | Data and invariants |
| --- | --- |
| `events` | Event identity, display metadata, event date, and IANA time zone. ID 1 is the legacy event. |
| `users` | Account identity, unique case-insensitive username, display name, password-hash field, and optional disabled timestamp. Phase 1 provisions no accounts. |
| `teams` | Teams use `(event_id, id)` as the primary key. Names are unique within each event. Team slugs can be reused in another event. |
| `event_memberships` | One row per event and user, with a manager or member role. Members require a team in the same event. A manager can have no team. |
| `team_aliases` | The normalized alias key is unique within each event. The foreign key binds aliases to a team in that event. The current voice parser still uses the Round 2 team vocabulary. |
| `itinerary_items` | An ordered event schedule with offset-aware start timestamps and teams in the same event. |
| `auth_sessions` | User-linked session token hashes, creation and expiration timestamps, and an optional revocation timestamp. Session issuance and validation are Phase 2 work. |
| `tasks` | Preserves the integer task ID, title, status, timestamps, and soft deletion. Requires an event and team. An optional assignee must belong to that same event and team. Version starts at 1 and increases on edit, completion, and deletion. |
| `activity` | Preserves activity IDs and timestamps. Each row has an event, task, action, and unique per-event sequence. Known actors must be members of the same event. Migrated history and Phase 1 actions have no authenticated actor. |
| `metadata`, `conversations`, `receipts` | Round 2 storage retained for compatibility. Copied receipts remain available for retry handling. The migration clears copied pending drafts because their confirmations lack a task version. |

The migration is tracked by `PRAGMA user_version`. The runner serializes migrations with `BEGIN IMMEDIATE`, applies DDL and data changes in one transaction, validates foreign keys, and records the version only after success. Version 1 startup can be repeated safely. A newer schema version is refused. App connections enforce foreign keys and use WAL after initialization.

## Prepare a Round 3 copy

Stop the Round 2 writer before the final cutover so new updates cannot arrive after the snapshot. Rehearse on an isolated copy first. Use a new destination in an existing writable directory on a filesystem that supports hard links. The migration uses SQLite's backup API to read the source, including committed WAL content. It validates a staged copy and publishes it without replacing an existing path. Keep the original with its Round 2 application for rollback. [SQLite Backup API](https://sqlite.org/backup.html)

On Windows, run from the project directory with the existing virtual environment:

```powershell
.\.venv\Scripts\python.exe -m backend.migrate .\data\eventsaathi.sqlite3 .\data\eventsaathi-phase1.sqlite3
$env:EVENTSAATHI_DB = (Resolve-Path .\data\eventsaathi-phase1.sqlite3).Path
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3000
```

For macOS or Linux, use `.venv/bin/python` and the equivalent environment assignment. For Docker, use a separate Phase 1 volume. Run `python -m backend.migrate` with the Round 2 volume mounted read-only and the new volume writable by the app user. The Phase 1 container expects the migrated file at `/data/eventsaathi.sqlite3`. A fresh database can also be initialized at an unused path without importing Round 2. Phase 1 startup refuses an unversioned Round 2 database in place.

## Compatibility and rollback

- `GET /api/dashboard` and `POST /api/conversation` still use the legacy event. The dashboard keeps the Round 2 fields and task team slugs. The compatibility activity feed continues to show creation and completion. SQLite also records edits and deletions.
- Migrated rows keep task and activity IDs, dates, status, and soft deletion. Activity sequences follow original activity ID order. Existing team IDs remain intact. Historical team keys outside the demo catalogue get a placeholder team so their tasks stay referentially valid.
- Before accepting writes on the new copy, rollback means stopping Phase 1 and switching to the Round 2 binary and original database or volume. Keep the Phase 1 copy for investigation. After accepting Phase 1 writes, quiesce writes and separately back up the Phase 1 database before reverting. Review or reconcile those writes before restoring service. The Round 2 schema cannot represent new event ownership metadata.
