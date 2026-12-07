# Round 3 Phase 2 authentication

## Start an isolated review instance

Use a fresh development database or migrate a copy. The app refuses to upgrade an existing Round 2 or Phase 1 database in place. To keep the earlier volume separate, use a dedicated Compose project:

```powershell
$env:EVENTSAATHI_PORT = "3300"
docker compose -p eventsaathi-phase2-review up --build -d
docker compose -p eventsaathi-phase2-review run --rm --entrypoint python eventsaathi -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
```

Run the setup command from an interactive terminal and choose a new password at the hidden prompt. Setup provisions the first manager only. The project creates a separate volume. Open http://localhost:3300 in the same machine's browser.

For a direct Windows run, build the frontend with `npm.cmd run build` and install `requirements.txt`. Run the following in a fresh shell from the project directory:

```powershell
$env:EVENTSAATHI_DB = Join-Path (Get-Location) 'data/phase2-review.sqlite3'
$env:EVENTSAATHI_AUTH_MODE = 'localhost'
.\.venv\Scripts\python.exe -m backend.setup_manager --db $env:EVENTSAATHI_DB --username finale-manager --name "Finale Manager"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3300
```

To keep existing data, stop writes and use `python -m backend.migrate SOURCE DESTINATION` with a new destination. Start with that migrated file and bootstrap the first account there. Version 2 preserves Phase 1 rows, adds enrollment and rate-limit tables, and puts new voice state in authenticated scope tables. Older anonymous drafts and receipts are inaccessible to application routes. See the [schema and copy-first migration guide](DATABASE.md) for rollback details.

## Manual UI review

1. Open the isolated URL. Sign in as the bootstrapped manager and confirm the account name, Manager role, and event selector.
2. Open **Teams**, choose a team, and generate an enrollment code. Share the code with the reviewer privately.
3. In a separate browser profile or private window, choose **Join with an enrollment code**. Create a test member account and verify that the dashboard lists only that team's tasks.
4. Sign in separately as the manager and create an open task for that team by voice or text. Refresh the member dashboard. Complete that task as the member and confirm the localized readback. Test Hindi, Hinglish, and English with the transcript visible. Refresh the manager dashboard to check the update.
5. Attempt a manager command from the member session and verify denial. Confirm that enrollment code reuse is rejected. Sign out and check that bookmarked dashboard URLs return to sign-in. If the manager has two events, switch between them and check that the previous assistant draft and task list are discarded.

## Permissions and API

| Capability | Event manager | Team member |
| --- | --- | --- |
| Open an event | Own active memberships | Own active memberships |
| View tasks and activity | Their event | Their event team |
| Create, edit, soft-delete, or reassign tasks | Their event | — |
| Complete tasks | Their event | Their team when assigned to them or unassigned |
| Edit event details, manage teams and members, issue codes | Their event | — |
| Create another event | Managers become managers of the new event | — |

The session endpoint lists authorized events. `/api/events/{event_id}` provides the dashboard, task reads and assignment, conversation, team and membership management, and enrollment codes. Event and team administration is available through the authenticated API. The Teams screen lets managers issue enrollment codes. Round 2 dashboard and conversation URLs still work for authorized users of the legacy event.

Sign-in, enrollment, logout, and session operations live under `/api/auth`. Browser mutations send `X-CSRF-Token`. Login and enrollment obtain a pre-authentication token from `GET /api/auth/csrf`. Authenticated requests use the session response's token. The API checks event membership before reading data, executing a command, or replaying a receipt. A voice confirmation must supply the exact proposal token, and the write rechecks role, assignment, and task version in the same SQLite transaction.

## Security and deployment boundaries

- Argon2id hashes passwords. The CLI accepts the bootstrap password through a hidden prompt. Session and enrollment code values are random, and SQLite stores only their digests.
- Sessions expire after eight hours and are revoked on logout. Session cookies are HttpOnly and SameSite Strict. In HTTPS mode they also use Secure and the `__Host-` prefix.
- Enrollment codes expire after 30 minutes and are consumed in the same transaction that creates the account. Managers can enroll users only within their own event and team catalogue.
- SQLite-backed rate limiting covers sign-in and enrollment. Same-origin checks and CSRF tokens protect writes. Authenticated API responses use `Cache-Control: no-store`.
- Drafts expire after 15 minutes. Drafts and retry receipts are bound to account, login session, event, and conversation. Changing event membership invalidates that user's stored workflow for the event.

Direct application startup defaults to `https`. Deploy behind a trusted TLS proxy, configure Uvicorn to trust forwarding headers only from that proxy, and preserve the original host and HTTPS scheme. The `localhost` mode is for a loopback listener or the loopback-published Compose service. Keep that mode off shared listeners. The app checks loopback host names in this mode. Docker Compose supplies the local mode by default and binds the host port to `127.0.0.1`. No external API key, delivery service, or paid provider is required.

Before public deployment, rehearse event isolation on the actual proxy and volume, review proxy-level abuse controls, and establish an operator-led account recovery process. IP-based limits depend on trustworthy client addresses and can affect users sharing a network. Keep the SQLite volume and backups access-controlled. Shared task updates currently require refresh.
