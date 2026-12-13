# EventSaathi

**Speak. Assign. Execute.**

A voice-first event operations desk for **Wispr × Scaler – India Runs on Voice**. EventSaathi helps event planners, vendors, and freelancers coordinate on-ground work for the livelihoods and small business theme.

## Start a fresh reviewer instance

From the Round 3 checkout, use Docker Desktop in Linux container mode or Docker Engine with Compose v2. The first build needs internet access for the base images and packages. Port 3300 below is loopback-only and the review project creates its own named SQLite volume.

```powershell
$env:EVENTSAATHI_PORT = '3300'
$env:EVENTSAATHI_AUTH_MODE = 'localhost'
docker compose -p eventsaathi-reviewer up --build -d --wait
if ($LASTEXITCODE -ne 0) { throw 'Reviewer deployment did not start' }
docker compose -p eventsaathi-reviewer exec eventsaathi python -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username reviewer-manager --name "Reviewer Manager"
if ($LASTEXITCODE -ne 0) { throw 'Manager setup failed. On an existing reviewer volume, sign in with the account already created.' }
Invoke-RestMethod -Uri 'http://localhost:3300/api/health' -ErrorAction Stop
```

Open <http://localhost:3300> and sign in as `reviewer-manager` using the password you entered at the hidden prompts. The bootstrap command is for a fresh volume. For a second role, open **Teams**, generate an enrollment code and open **Join with an enrollment code** in a separate browser profile. Choose the fictional seed event to try the walkthrough. No API key or `.env` file is needed.

Docker is optional. [Direct Windows setup](#build-and-run-directly-on-windows) runs the same local app. For laptop and phone testing, use [private HTTPS on a trusted LAN](docs/PHASE5.md#private-https-on-a-trusted-lan). Keep certificate files outside the checkout and trust the issuing CA on both devices. The finale build is intended for private review.

## Phase 7.4 acceptance

The Phase 7 localhost build passed the private two-browser jury rehearsal. The operator reported 265 backend and 37 frontend tests passed (302 total), and earlier headless testing passed 96 responsive checks. English, Hindi and Hinglish readiness queries passed. The Production Executive completed a task by voice, the manager view synchronized, and a read-only SQLite query confirmed one completion activity after a repeated confirmation.

Intermittent speech recognition errors were recoverable through the editable transcript. Physical mobile and Phase 7 HTTPS acceptance remain untested. Public deployment is NO-GO while dependency advisories remain open. [Phase 7.4 acceptance report](docs/PHASE7_4.md)

## Round 3 verification

The counts below are the previously verified Round 3 application baseline. The follow-up Phase 6 changes add operator documentation and a recovery helper.

| Check | Final result |
| --- | --- |
| Backend in Windows PowerShell | 188 passed, with one non-blocking Starlette/AnyIO deprecation warning |
| Frontend | 29 passed |
| Total automated tests | 217 passed |
| Responsive layout checks | 90 previously passed, counted separately |
| Physical Android and laptop | Private HTTPS, cross-device task completion with the manager dashboard reaching 100%, and Android keyboard accessibility passed |
| Physical assistant queries | “Show Production tasks”, “शो प्रोडक्शन टास्क”, “Production team ke tasks batao” and “Mere tasks batao” passed. “Show Hospitality tasks” as a Production member disclosed no unauthorized task data. |

Eight migration tests previously failed at the Windows hard-link operation in the restricted Codex sandbox. All passed in the unrestricted Windows PowerShell run. The production Vite build and both Compose configuration checks passed during Phase 5.1.

Speech recognition depends on browser, device, locale and speech-service availability. The editable transcript and manual controls are available as fallbacks. Physical iOS compatibility remains unverified. Use a trusted private LAN and trust the issuing CA on the demo devices. If the laptop IP changes, regenerate the server certificate with the new IP in its SAN using the existing CA, then update the HTTPS host and bind settings. [Acceptance details and LAN IP change procedure](docs/PHASE5.md#change-the-lan-ip-and-reissue-the-server-certificate)

See the [finale setup and acceptance runbook](docs/PHASE6_2.md) and [network recovery guide](docs/PHASE6_3.md). The operator verified current-hotspot diagnostics, the healthy-address preflight, and localhost fallback. The new helper's live network-changing path, campus Wi-Fi compatibility, and fresh-task physical voice rehearsal remain unverified.

## Round 3 Phase 4.1 review

Task-card actions open manual forms or confirmations. The assistant remains available for separately initiated voice commands and supports explicit Kolkata calendar deadlines. See the [stabilization findings, Docker rebuild and manual review guide](docs/PHASE4_1.md).

## Round 3 Phase 4 review

The event workspace now syncs shared tasks, personal assignments, notifications and execution issues. Team members can start or complete eligible tasks from **My Tasks** or through the assistant. See the [Phase 4 setup, migration and two-account walkthrough](docs/PHASE4.md).

## Round 3 Phase 3 review

Sign in to **My Events** to search and open authorized events. Managers can organize event details, teams, invitations and itinerary. The assistant supports authorized event switching and named queries in addition to the existing Hindi, Hinglish and English task workflows. See the [Phase 3 setup, migration and walkthrough](docs/PHASE3.md) and [authentication guide](docs/AUTHENTICATION.md).

## Deployment and storage

The frontend and API share one origin. Docker Compose defaults to loopback on port 3000 when `EVENTSAATHI_PORT` is unset. `.env.example` documents optional settings. A named volume keeps SQLite data across container restarts. The container listens on port 3000 internally and checks `/api/health`.

Use a separate Compose project and volume for private HTTPS. The proxy publishes HTTPS on the intended private LAN interface and the backend stays on an internal network. For a fresh HTTPS volume, run the interactive manager bootstrap with `docker compose exec` in the running backend. Follow the [private HTTPS setup](docs/PHASE5.md#private-https-on-a-trusted-lan) for certificate filenames, host and bind settings, and Android trust. Keep the public internet off this demo deployment.

## Demo walkthrough

1. Open the **Voice assistant** and choose **Hinglish**, **Hindi**, or **English**.
2. Tap the microphone and allow browser access. Say “Stage decoration 5 baje tak complete karna hai, production team ko assign karo.”
3. Pause. EventSaathi asks whether you meant 5 AM or 5 PM. Say “shaam” or “5 PM.” The assistant then reads back the task name, team, and deadline. You can edit the transcript and send a corrected command before confirming.
4. Say “haan” or “yes” when the microphone resumes. You can also use **Confirm** or type the reply. Check the task board and recent activity.
5. Say “Mark stage decoration as completed” and confirm again. The task status and event progress update.
6. Try “Create a task to print direction signs”. Reply “Logistics team” and then “4:30 PM tomorrow” when asked for the missing details.

| Language | Assign a task | Complete a task |
| --- | --- | --- |
| English | Assign flower arrangement to the production team by 7 PM today. | Mark flower arrangement as completed. |
| Hindi | मंच की सजावट शाम ५ बजे तक पूरा करना है, प्रोडक्शन टीम को सौंप दो। | मंच की सजावट पूरी हो गई। |
| Hinglish | Stage decoration 5 baje tak complete karna hai, production team ko assign karo. | Stage decoration complete mark karo. |

Deadlines use India Standard Time. The parser supports today, tomorrow, 24-hour times, AM/PM, and `baje`/`बजे`. For a time such as “5 baje,” EventSaathi asks for AM or PM before requesting confirmation. You can also specify “shaam ke 5 baje,” “subah 9 baje,” “kal dopahar 2 baje,” or “aaj raat 8 baje” in the original command.

## Ask about the event or change an instruction

- Say “Show today's pending tasks”, “Aaj ke pending tasks batao”, “आज के पेंडिंग टास्क बताओ” or “आज के बाकी काम बताओ”. Each lists the open tasks due on today’s Kolkata date. Say “List pending tasks” for all open tasks.
- Say “आज के पूरे काम बताओ”, “Check event progress” or “Aaj ka schedule batao” for completed tasks, progress or today’s itinerary. The assistant reads a short summary and shows the full list in the conversation.
- Start an assignment with an explicit command such as “Create a task…” or “Assign…”. If asked for the title, say “task name is…”. Unrelated speech has no effect.
- Say “Change the deadline to 6 PM” or “Rename to…” before confirming to correct a draft. Say “Cancel”, “Nahi”, “Rehne do” or “रद्द करो” to discard it.
- Use **Edit** or **Delete** on a task card, or say “Edit task number one” or “Delete task number one”. For an edit, give a new name, team or deadline. Say yes or haan only after reviewing the readback.

## Voice and text

Use a browser with Web Speech recognition support, such as Chrome on localhost. Recognition can depend on the browser’s hosted speech service. FastAPI parses transcripts locally and speech synthesis uses the browser’s available voices. English (India) uses `en-IN`, with English (US) at `en-US` and English (UK) at `en-GB` available as manual alternatives. Hindi and Hinglish use `hi-IN` for recognition. The local parser accepts Hindi, English, and mixed transcripts.

If recognition or microphone permission is unavailable, type in **Transcript** and use the send button. **Try an example** fills the field. The conversation shows assistant replies and lets you replay the latest one.

### Diagnose English voice recognition

Add `?voiceDebug=1` to the app URL to show the temporary diagnostics panel. With the reviewer setup, open <http://localhost:3300/?voiceDebug=1>. Select **English (India)**, tap the microphone, and say “Assign flower arrangement to the production team by 7 PM today.” Compare the instance locale, raw and final transcripts, and backend-received text and intent. The backend should receive the transcript in English mode and report the `create` intent.

If the panel shows `language-not-supported`, or if English (India) consistently produces no usable transcript, try **English (US)** or **English (UK)** and repeat the same command. Errors such as `not-allowed`, `audio-capture`, and `network` indicate permission, microphone, or service issues rather than a parser rejection. Use the same command in the text box as a separate backend check.

Changing the speech option aborts the previous capture and clears the unfinished conversation in the UI. Existing tasks are preserved. Diagnostics are opt-in and kept in the current page. The debug echo is not stored in the database.

## Build and run directly on Windows

Use Node.js 22 and Python 3.11. The commands use a separate reviewer database. Run the manager setup once for that file, then open <http://localhost:3300> and sign in.

```powershell
npm.cmd ci
npm.cmd run build
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:EVENTSAATHI_DB = Join-Path (Get-Location) 'data/round3-reviewer.sqlite3'
$env:EVENTSAATHI_AUTH_MODE = 'localhost'
.\.venv\Scripts\python.exe -m backend.setup_manager --db $env:EVENTSAATHI_DB --username reviewer-manager --name "Reviewer Manager"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3300
```

On macOS or Linux, use `npm` and `.venv/bin/python` and set the same environment variables in your shell.

## Round 2 release verification

| Check | Verified result |
| --- | --- |
| Backend automated tests | 75 passed |
| Frontend automated tests | 12 passed |
| Production frontend build | Passed |
| Manual live recognition | Pending-task queries passed in English (India), English (US), and English (UK). |
| Manual Hinglish workflow | The end-to-end workflow passed. |
| Docker Compose configuration | Validated without an environment file or API keys, with the default loopback binding on port 3000. |

The English live result covers pending-task queries. The automated frontend tests exercise browser event handling with test doubles.

## Run the current automated checks

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd test
docker compose config --quiet
```

Backend tests use temporary SQLite databases and cover multilingual creation and completion, AM/PM clarification, Kolkata date boundaries, concurrent confirmations, cancellation, retries, and persistence. Additional cases cover intent routing, localized database queries, unrelated speech, revised proposals, and confirmed edit/delete. Frontend unit tests simulate speech events, including duplicate results and no-speech errors, and check Kolkata date and time formatting.

## Dependencies and limitations

- The frontend uses React 18, Tailwind CSS 3, Vite 6, and Lucide icons. The build image uses Node.js 22 and installs from the npm lockfile.
- The API runs on Python 3.11 with FastAPI, Uvicorn, the Python SQLite module, and tzdata for Asia/Kolkata. The test suite also uses pytest, HTTPX, and Node’s built-in test runner.
- Voice input requires a compatible browser, microphone permission, and the browser’s speech recognition service. The service may require internet access and vary by locale. Text commands work without speech recognition. Spoken replies depend on the system voices available to the browser.
- The parser handles the commands in this README using local rules. Open-ended requests and unrecognized phrasing may need to be rephrased or entered through the transcript box.
- Fresh installations include one fictional event and sample tasks. Managers can create additional events and event-specific teams. The sample itinerary is seeded for the first startup date. Today’s queries follow the current date in Kolkata.

## Round 3 Phase 1 database guide

For the Phase 1 baseline, start against a fresh database or an explicitly migrated copy. The app refuses to migrate a Round 2 database in place. See the [schema and copy-first migration guide](docs/DATABASE.md) and [migration verification report](docs/MIGRATION_VERIFICATION.md).

## Application structure

- `src/` contains the React and Tailwind dashboard and Web Speech implementation.
- `backend/` contains the FastAPI service, local parser, and SQLite store.
- The demo event, teams, people, tasks, and itinerary are fictional.
- `GET /api/health` checks the service. Authenticated workspaces use `/api/events/{event_id}` routes for dashboards, task actions and the assistant. Application access is enforced by event and team membership. Dashboard updates use conditional polling.
