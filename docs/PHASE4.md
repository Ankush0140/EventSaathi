# Round 3 Phase 4 review

## Run with isolated data

Use a fresh development database or migrate a copy. For Compose, choose a new project so it gets its own SQLite volume. Port 3000 is used by default. Set `$env:EVENTSAATHI_PORT = '3300'` if port 3000 is already occupied.

```powershell
docker compose -p eventsaathi-phase4-review config --quiet
docker compose -p eventsaathi-phase4-review up --build -d
docker compose -p eventsaathi-phase4-review run --rm --entrypoint python eventsaathi -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
```

Open [localhost:3000](http://localhost:3000) or the configured host port. No external API key or `.env` file is needed. Stop with `docker compose -p eventsaathi-phase4-review down` to retain the review volume.

For direct Windows startup, use the project virtual environment and a new database path:

```powershell
npm.cmd ci
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd run build
$env:EVENTSAATHI_DB = Join-Path (Get-Location) 'data/phase4-review.sqlite3'
$env:EVENTSAATHI_AUTH_MODE = 'localhost'
.\.venv\Scripts\python.exe -m backend.setup_manager --db $env:EVENTSAATHI_DB --username finale-manager --name "Finale Manager"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3000
```

## Upgrade and rollback

[Schema version 4](../backend/migrations/0004_task_coordination.sql) adds priority and in-progress state without recreating task or activity records. Existing pending tasks retain the historic `open` value. In-progress tasks use a separate SQLite flag and are exposed as `in_progress` in the dashboard and task API. Versions, completed and deleted timestamps, task IDs and task history are preserved. The migration adds issues and notifications and resets transient voice drafts, receipts and selected workspaces.

Use a new destination and retain the original file and previous build. Run `python -m backend.migrate SOURCE DESTINATION` and start Phase 4 with `EVENTSAATHI_DB` pointing to the migrated copy. The app refuses to upgrade the original in place. Roll back by stopping Phase 4 and pointing the Phase 3 build at the untouched source. Changes made to the copy after cutover need reconciliation if the team rolls back.

## Review with two accounts

1. Sign in as manager and open an event. In **Teams**, generate an enrollment code for Production. Enroll a member using a distinct browser profile or private window, then open the event in both sessions.
2. As manager, create a task through the assistant and confirm. In **Task board → Manage**, assign it to the enrolled member and set a priority. Confirm the member's **My Tasks** and notification count update within the next visible polling interval. Select a notification and mark it as read.
3. In the member session, ask “Show my pending tasks” or “मेरे बाकी काम बताओ।” Say or type “Mark stage setup as in progress,” confirm the event and task in the readback, then complete it. Check the manager dashboard and recent activity without using the browser's reload button.
4. Open two tabs in the manager profile and keep one pending proposal in each. Switch events in the first tab. Its previous proposal is cleared. Confirm the second tab's task and verify it is created only in the second tab's event. In a separate test, open a task editor, change that task from another manager tab, then verify the stale editor asks you to review the latest version.
5. Ask “Aaj ke overdue tasks batao” and “Aaj ka briefing batao”. Use a task with a deadline already past in Asia/Kolkata. Briefing includes today's itinerary and counts of unfinished and overdue tasks in scope.
6. In **Issues**, enter a title, description, priority and optional team. Select **Review with assistant** and confirm. Alternatively say “Stage lighting mein problem hai, urgent issue report karo,” then provide the requested description. Verify that managers receive the urgent notification and can resolve the issue. Members can see their own reports and issues associated with their team.
7. Test a real microphone in each language, resize to a phone-width viewport, and try a network interruption. The application preserves the current transcript and draft through background refresh. A browser page reload creates a fresh workspace.

## Design and operating limits

- The dashboard polls about every five seconds while visible, refreshes after a successful write and on focus or reconnection, and displays the last successful synchronization in IST. It uses permission-scoped ETags and SQLite read transactions. A conditional request still builds the scoped snapshot on the server. Polling, issue history and the SQLite single-writer queue should be load-tested for larger events.
- Explicit workspaces are isolated by authentication session and workspace ID. Confirmations also require the originating event, account, conversation and a matching proposal token. Existing unscoped API clients use a compatibility workspace. Browser reloads and deliberate event switches require fresh proposals.
- Managers can manage any active task in their event. Team members can start or complete tasks assigned to them or to their entire team. Team members share team task visibility, while **My Tasks** filters out work assigned to other individuals. Assignment notifications use generic text, so reassignment notices do not carry task details into a different team's view.
- Notification history displays the latest unread items first. Delivery is in-app and scoped to the signed-in account. Shared deployment still requires the existing HTTPS configuration and proxy and database review.
- Voice commands use a local, deterministic multilingual parser. Speech recognition and readback use browser capabilities. The text fallback covers the same command paths.

## Changed files

| Area | Files |
| --- | --- |
| Execution and storage | `backend/coordination.py`, `backend/event_routes.py`, `backend/store.py`, `backend/main.py` |
| Workspace and assistant | `backend/event_management.py`, `backend/event_voice.py`, `backend/voice_routes.py`, `backend/conversation.py`, `backend/intent.py`, `backend/parser.py`, `backend/replies.py` |
| Migration | `backend/migrations/0004_task_coordination.sql`, `backend/migrations/__init__.py` |
| React UI and synchronization | `src/Coordination.jsx`, `src/sync.js`, `src/Assistant.jsx`, `src/Auth.jsx`, `src/Dashboard.jsx`, `src/api.js`, `src/main.jsx`, `src/style.css` |
| Tests and docs | `tests/test_coordination.py`, `tests/sync.test.js`, `tests/test_auth.py`, `tests/test_events.py`, `package.json`, `README.md`, `docs/PHASE4.md` |


## Verification results

| Check | Result |
| --- | --- |
| Phase 3 baseline | 108 backend and 18 frontend tests passed before commit `96f115d7d51b148ebd5d4d11d7b82a8b8eea8f31`. |
| Phase 4 backend | 119 passed. The existing Starlette/AnyIO deprecation warning remains. |
| Phase 4 frontend | 22 passed. |
| Vite production build | Passed. |
| Migration | An isolated version 3 fixture upgraded to version 4. Source bytes, task IDs and versions, status and completion and deletion dates were checked. The migrated copy passed SQLite foreign-key validation. |
| Direct HTTP | Manager and member held separate login cookies on `localhost:3000`. Verified the compiled bundle, unchanged response with a valid ETag, assignment notification, member completion, manager resync, cross-event access denial and two-workspace proposal isolation. |
| Browser | The Chrome connector was unavailable and the in-app browser returned `net::ERR_CONNECTION_TIMED_OUT` for `http://localhost:3000`. The two-account visual walkthrough, mobile-device checks and live microphone remain unverified. |
| Docker Compose | Isolated project configuration passed without a local `.env`. Docker runtime startup remains pending. The engine reported `permission denied while trying to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`. |
