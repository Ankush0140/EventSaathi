# Round 3 Phase 3 review

## Run with isolated data

The application requires a recent supported Python runtime, Node for the frontend build, and SQLite. The production container serves the built React app and FastAPI on one origin. Compose needs the Docker Linux engine and defaults to `http://localhost:3000`. Use a separate Compose project and volume:

```powershell
docker compose -p eventsaathi-phase3-review config --quiet
docker compose -p eventsaathi-phase3-review up --build -d
docker compose -p eventsaathi-phase3-review run --rm --entrypoint python eventsaathi -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
```

If port 3000 is occupied, set `$env:EVENTSAATHI_PORT = '3300'` before starting and use that port in the browser. Choose a password at the interactive hidden prompt. No external API key or `.env` file is required. To stop the review instance while retaining its SQLite volume, run `docker compose -p eventsaathi-phase3-review down`.

For a direct Windows run from the project directory, install the frontend and backend dependencies first, and use a new database path:

```powershell
npm.cmd ci
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd run build
$env:EVENTSAATHI_DB = Join-Path (Get-Location) 'data/phase3-review.sqlite3'
$env:EVENTSAATHI_AUTH_MODE = 'localhost'
.\.venv\Scripts\python.exe -m backend.setup_manager --db $env:EVENTSAATHI_DB --username finale-manager --name "Finale Manager"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3000
```

## Upgrade an isolated copy

Stop writes to the source before cutover. Use a new destination and retain the original database and previous application build for rollback.

```powershell
.\.venv\Scripts\python.exe -m backend.migrate "path-to-existing.sqlite3" "data/phase3-migrated.sqlite3"
$env:EVENTSAATHI_DB = Join-Path (Get-Location) 'data/phase3-migrated.sqlite3'
```

The migration uses SQLite's backup API and validates foreign keys on the destination. Version 3 adds categories, date ranges, descriptions and lifecycle status to events. Upgraded events start Active with their original date as both start and end. It keeps existing IDs, task and activity history, memberships, codes and itinerary rows. Legacy itinerary rows can be edited to add end times, locations and notes. New itinerary entries use Asia/Kolkata, one date per activity, and a responsible event team. New invitation rows can target an existing username. The migration clears old voice drafts on the copy, and scoped retry receipts are subject to the new authorization context.

For rollback, stop version 3 and repoint the previous release to the untouched source. Changes made to the migrated copy after cutover stay there. Reconcile them before discarding the copy.

## Walk through the multi-event flow

1. Sign in as manager. In **My Events**, create two events, such as **Goa Wedding** and **Corporate R&R**. Review the category, date range and status. Search by city or name and filter by status.
2. Open one event. Open **Teams**, add starter templates, then create or edit a team and add Roman and Devanagari aliases. In **Itinerary**, add activities for different teams and, for a multi-day event, more than one date.
3. Issue a code without a target username. In a separate browser profile use **Join with an enrollment code** on the sign-in page to create a member. In the second event, issue a code targeted to that existing username. Have the member sign in and redeem it from **My Events**. Verify that the code cannot be redeemed twice and that unrelated events, other teams' tasks and other teams' itinerary items are unavailable to the member.
4. Open either authorized event as manager. In the assistant, say or type `Goa wedding ke pending tasks batao` to read that event without switching. Say `Switch to Corporate R&R` to change the workspace. Try `Aaj ka schedule batao` or `आज का कार्यक्रम बताओ` to read that event's activities for the current Kolkata date.
5. Start a task assignment and leave it waiting for confirmation. Switch to another event and back. A prior “yes” or confirmation token cannot confirm the old proposal. For a fresh proposal, confirm in place and check the counts in My Events.
6. Archive an event from its card and reopen it. The dashboard, schedule and history remain visible. Try changing a task or itinerary item to verify write protection. An authorized manager can reopen the event by editing its status.
7. Repeat the workspace and microphone checks on a supported desktop and mobile browser. Test both voice and editable text transcripts.

## Operating limits

- Named voice queries use supported language patterns and the event name stored in My Events. Partial names must identify exactly one authorized event. Use the event picker when a spoken name is ambiguous or a different script or transliteration is recognized.
- The active selection is shared by tabs using the same login cookie. A switch invalidates pending proposals for that login session. Reopen the event before submitting commands from a tab that shows the previous workspace.
- Status changes are manual. The itinerary supports same-day activities, with multi-day events modelled as separate dated entries. Existing members redeem invitations with the account they were issued for. Existing or revoked memberships remain managed through the membership endpoint.
- Browser speech depends on browser support, microphone permissions and the browser's recognition service. Shared task updates still require refresh. Secure shared hosting continues to require HTTPS and review of the trusted proxy, login abuse controls, and database backup access. See the [authentication guide](AUTHENTICATION.md).

## Verification

- Phase 2 was committed as `f66c7205fa0b05fa16553f03edf8f4efc63f4155` after 99 backend and 15 frontend tests passed.
- Phase 3 ran 108 backend tests and 18 frontend tests. The backend run reports the existing Starlette/AnyIO deprecation warning. The Vite production build and `git diff --check` passed.
- A version 2 fixture migrated to a separate version 3 file. The source stayed byte-identical. The copied itinerary, event date and foreign keys were verified.
- An isolated direct HTTP run served the compiled frontend at `http://localhost:3000`. It verified manager sign-in, event creation, eight starter teams, itinerary, an English event-switch command and task confirmation, a Hinglish itinerary query, pending counts, enrollment and member isolation, and archive write protection.
- Compose configuration validation passed. Docker Desktop reported `permission denied while trying to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`, so container startup is pending.
- The headless browser readiness check timed out. Visual, physical-device and live microphone verification remain pending.

## Files changed

| Area | Files |
| --- | --- |
| Event API and storage | `backend/event_management.py`, `backend/event_routes.py`, `backend/store.py`, `backend/main.py` |
| Authorization and invitations | `backend/accounts.py`, `backend/auth.py` |
| Assistant | `backend/event_voice.py`, `backend/voice_routes.py`, `backend/conversation.py`, `backend/replies.py`, `src/Assistant.jsx` |
| SQLite migration | `backend/migrations/0003_event_management.sql`, `backend/migrations/__init__.py` |
| React UI | `src/MyEvents.jsx`, `src/Management.jsx`, `src/events.js`, `src/Auth.jsx`, `src/Dashboard.jsx`, `src/main.jsx`, `src/style.css` |
| Tests | `tests/test_events.py`, `tests/test_auth.py`, `tests/test_migrations.py`, `tests/events.test.js`, `package.json` |
| Documentation | `README.md`, `docs/PHASE3.md` |
