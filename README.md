# EventSaathi

**Speak. Assign. Execute.**

A voice-first event operations desk for **Wispr × Scaler – India Runs on Voice**. EventSaathi helps event planners, vendors, and freelancers coordinate on-ground work for the livelihoods and small business theme.

## Round 3 Phase 5 and 5.1 acceptance

Phase 5 adds role-specific workspaces, a mobile-friendly assistant, multilingual task queries and optional private HTTPS.

| Check | Final result |
| --- | --- |
| Backend in Windows PowerShell | 188 passed, with one non-blocking Starlette/AnyIO deprecation warning |
| Frontend | 29 passed |
| Total automated tests | 217 passed |
| Responsive layout checks | 90 previously passed, counted separately |
| Physical Android and laptop | Private HTTPS at `https://192.168.0.111`, cross-device task completion with the manager dashboard reaching 100%, and Android keyboard accessibility passed |
| Physical assistant queries | “Show Production tasks”, “शो प्रोडक्शन टास्क”, “Production team ke tasks batao” and “Mere tasks batao” passed. “Show Hospitality tasks” as a Production member disclosed no unauthorized task data. |

Eight migration tests previously failed at the Windows hard-link operation in the restricted Codex sandbox. All passed in the unrestricted Windows PowerShell run. The production Vite build and both Compose configuration checks passed during Phase 5.1.

Speech recognition depends on browser, device, locale and speech-service availability. The editable transcript and manual controls are available as fallbacks. Physical iOS compatibility remains unverified. Use a trusted private LAN and trust the issuing CA on the demo devices. If the laptop IP changes, regenerate the server certificate with the new IP in its SAN using the existing CA, then update the HTTPS host and bind settings. [Acceptance details and LAN IP change procedure](docs/PHASE5.md#change-the-lan-ip-and-reissue-the-server-certificate)

For first-time manager setup on a fresh private HTTPS database, use the running backend so the command shares its fixed IP:

```powershell
docker compose -f compose.https.yml -p eventsaathi-round3-https exec eventsaathi python -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
```

## Round 3 Phase 4.1 review

Task-card actions open manual forms or confirmations. The assistant remains available for separately initiated voice commands and supports explicit Kolkata calendar deadlines. See the [stabilization findings, Docker rebuild and manual review guide](docs/PHASE4_1.md).

## Round 3 Phase 4 review

The event workspace now syncs shared tasks, personal assignments, notifications and execution issues. Team members can start or complete eligible tasks from **My Tasks** or through the assistant. See the [Phase 4 setup, migration and two-account walkthrough](docs/PHASE4.md).

## Round 3 Phase 3 review

Sign in to **My Events** to search and open authorized events. Managers can organize event details, teams, invitations and itinerary. The assistant supports authorized event switching and named queries in addition to the existing Hindi, Hinglish and English task workflows. See the [Phase 3 setup, migration and walkthrough](docs/PHASE3.md) and [authentication guide](docs/AUTHENTICATION.md).

## Docker configuration

Use Docker Engine with Linux containers and the Docker Compose v2 plugin. On Windows, start Docker Desktop in Linux container mode. Make sure host port 3000 is available. The first build needs network access to the public container and package registries. For review, use the isolated Compose project and manager setup described above. For an already prepared database, start the configured project:

```sh
docker compose up
```

Open **http://localhost:3000**. Use `docker compose up --build` after changing the code. No API keys or environment file are required.

The frontend and API share one origin. A named volume holds the SQLite data across container restarts and `docker compose down`. The default binding is loopback-only (`127.0.0.1:3000`). `.env.example` documents the optional `EVENTSAATHI_PORT` override. The container always listens on port 3000 and checks `/api/health`.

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

Open http://localhost:3000/?voiceDebug=1 to show the temporary diagnostics panel. Select **English (India)**, tap the microphone, and say “Assign flower arrangement to the production team by 7 PM today.” Compare the instance locale, raw and final transcripts, and backend-received text and intent. The backend should receive the transcript in English mode and report the `create` intent.

If the panel shows `language-not-supported`, or if English (India) consistently produces no usable transcript, try **English (US)** or **English (UK)** and repeat the same command. Errors such as `not-allowed`, `audio-capture`, and `network` indicate permission, microphone, or service issues rather than a parser rejection. Use the same command in the text box as a separate backend check.

Changing the speech option aborts the previous capture and clears the unfinished conversation in the UI. Existing tasks are preserved. Diagnostics are opt-in and kept in the current page. The debug echo is not stored in the database.

## Build and install directly on Windows

Build the frontend and install the backend dependencies, then use the isolated database and account setup in the authentication guide.

```powershell
npm.cmd ci
npm.cmd run build
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On macOS or Linux, use `npm` and `.venv/bin/python`.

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
- Fresh installations include one fictional event and sample tasks. Phase 2 supports additional authorized events and event-specific teams. The sample itinerary is seeded for the first startup date. Today’s queries follow the current date in Kolkata.

## Round 3 Phase 1 database guide

For the Phase 1 baseline, start against a fresh database or an explicitly migrated copy. The app refuses to migrate a Round 2 database in place. See the [schema and copy-first migration guide](docs/DATABASE.md) and [migration verification report](docs/MIGRATION_VERIFICATION.md).

## Application structure

- `src/` contains the React and Tailwind dashboard and Web Speech implementation.
- `backend/` contains the FastAPI service, local parser, and SQLite store.
- The demo event, teams, people, tasks, and itinerary are fictional.
- The API exposes `GET /api/health`, `GET /api/dashboard`, and `POST /api/conversation`.
