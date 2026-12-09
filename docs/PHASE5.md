# Phase 5 workspace and private HTTPS review

Phase 4.1 is preserved at `35bd6b59629fb960a5f0afd8b6d358b10e2e0a66` with all 193 baseline tests passing and a successful production build. The reviewer’s Docker and Chrome acceptance is recorded in [PHASE4_1.md](PHASE4_1.md). Phase 5 and 5.1 acceptance is recorded here for the `round3-development` branch.

## Workspace changes

- The manager overview prioritizes event-wide task progress and assignment actions. The team-member overview shows personal progress, overdue work and actionable tasks. Both have a shortcut that focuses the assistant without turning on the microphone.
- Sign-in and enrollment share a clear form layout. My Events cards group dates, venue, status, progress, pending tasks and assigned teams. Create and Edit bring the event form into view.
- Task cards separate status, ownership, deadline and manual actions. Team, itinerary, issue and notification screens share accessible controls and the same spacing, focus and alert styles.
- The assistant displays the selected event, recording and processing states, correction suggestions, successful replies and a localized proposal summary beside Confirm and Cancel. Editable transcript and manual task dialogs use the existing handlers.
- Small layouts use a single compact navigation row, single-column content, wrapping controls and 44px primary touch targets. The transcript uses a readable input size and scroll margin. Compatible browsers resize the layout viewport for the keyboard.

## Deployment choices

### Existing localhost mode

The default Compose file still binds the application to loopback. Use a separate review project to create a new SQLite volume:

```powershell
$env:EVENTSAATHI_PORT = '3301'
docker compose -p eventsaathi-phase5-local up --build -d --wait
docker compose -p eventsaathi-phase5-local ps
Invoke-RestMethod 'http://localhost:3301/api/health'
```

Run the interactive first-manager command in the fresh project if needed:

```powershell
docker compose -p eventsaathi-phase5-local exec eventsaathi python -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
```

### Private HTTPS on a trusted LAN

Use the standalone [HTTPS Compose configuration](../compose.https.yml). Caddy alone publishes port 443. FastAPI uses `172.30.238.3` on the private Docker network and trusts forwarded headers only from Caddy at `172.30.238.2`. Caddy preserves the host and sets proxy headers for the actual connection. HTTPS mode keeps secure, HttpOnly, SameSite Strict cookies, CSRF and event authorization. [Caddy proxy headers](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy), [Uvicorn deployment](https://uvicorn.dev/deployment/)

1. Choose a private DNS hostname that both devices resolve to the laptop’s LAN address. Obtain a certificate with that hostname in its SAN, and use a CA the laptop and phone trust. Keep the certificate chain and private key outside the repository as `fullchain.pem` and `privkey.pem`. Private CA trust should be installed only on the test devices through the normal trust settings. Keep the CA signing key offline.
2. Set the host, certificate directory and laptop LAN address in PowerShell. Use a trusted local network and limit inbound TCP 443 to the test network or devices. The example addresses below are placeholders. With the bind variable omitted, the profile publishes only to `127.0.0.1`.
3. Run from the EventSaathi repository. Use a dedicated Compose project and volume.

```powershell
$env:EVENTSAATHI_HTTPS_HOST = 'eventsaathi.home.arpa'
$env:EVENTSAATHI_HTTPS_BIND = '192.168.1.25'
$env:EVENTSAATHI_TLS_DIR = 'C:\Private\EventSaathiTLS'
docker compose -f compose.https.yml -p eventsaathi-phase5-lan config --quiet
docker compose -f compose.https.yml -p eventsaathi-phase5-lan up --build -d --wait
docker compose -f compose.https.yml -p eventsaathi-phase5-lan ps
Invoke-RestMethod "https://$env:EVENTSAATHI_HTTPS_HOST/api/health"
docker compose -f compose.https.yml -p eventsaathi-phase5-lan exec eventsaathi python -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
```

Open the same HTTPS URL on both devices. Sign in with separately enrolled accounts and test synchronization. Use the DNS hostname or literal IP listed in the certificate SAN. Keep protocol, host and port consistent with the browser’s origin. If a Docker network already uses `172.30.238.0/28`, change the subnet, both fixed addresses and Uvicorn trust address together. Leave localhost mode on the default loopback profile and keep the private deployment off public interfaces.

### Recreate the existing Android HTTPS review deployment

Docker Desktop reported `Address already in use` because the backend received `172.30.238.2` dynamically before Caddy could claim it. The subnet remains `172.30.238.0/28` with gateway `172.30.238.1`. The backend now reserves `172.30.238.3`, and Caddy reserves `172.30.238.2`. Uvicorn trusts only `172.30.238.2`, and the backend publishes no host port.

The latest Android review used `https://192.168.0.111`. The Caddy site accepts that IP as its host, and `default_sni` selects the configured certificate when the TLS client omits SNI, as IP-address clients can. The mkcert certificate needs `192.168.0.111` in an IP SAN. Caddy still loads `fullchain.pem` and `privkey.pem`, and the client still verifies the certificate and its CA. [Caddy site addresses](https://caddyserver.com/docs/caddyfile/concepts), [Caddy default SNI](https://caddyserver.com/docs/caddyfile/options#default-sni), [Caddy certificate files](https://caddyserver.com/docs/caddyfile/directives/tls)

Run in Windows PowerShell. Use the existing certificate directory when prompted. The volume preflight prevents an accidental start with a new, empty database. These commands recreate only the `eventsaathi-round3-https` project and keep its named volume. Leave the project on port 3001 running.

```powershell
# Run from the EventSaathi repository root.
$env:EVENTSAATHI_HTTPS_HOST = '192.168.0.111'
$env:EVENTSAATHI_HTTPS_BIND = '192.168.0.111'
$env:EVENTSAATHI_TLS_DIR = (Resolve-Path -LiteralPath (Read-Host 'Existing directory containing fullchain.pem and privkey.pem') -ErrorAction Stop).Path
foreach ($file in 'fullchain.pem', 'privkey.pem') {
    if (-not (Test-Path -LiteralPath (Join-Path $env:EVENTSAATHI_TLS_DIR $file) -PathType Leaf)) {
        throw "Missing $file in the TLS directory"
    }
}
docker volume inspect eventsaathi-round3-https_eventsaathi-https-data --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Expected HTTPS database volume not found' }
docker compose -f compose.https.yml -p eventsaathi-round3-https config --quiet
if ($LASTEXITCODE -ne 0) { throw 'HTTPS Compose configuration failed validation' }
docker compose -f compose.https.yml -p eventsaathi-round3-https down
if ($LASTEXITCODE -ne 0) { throw 'Could not stop the HTTPS review project' }
docker compose -f compose.https.yml -p eventsaathi-round3-https up --build -d --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'HTTPS review project did not start' }
docker compose -f compose.https.yml -p eventsaathi-round3-https ps
docker network inspect eventsaathi-round3-https_backend --format '{{range .Containers}}{{println .Name .IPv4Address}}{{end}}'
Invoke-RestMethod -Uri 'https://192.168.0.111/api/health'
```

Expect the backend on `172.30.238.3/28`, Caddy on `172.30.238.2/28`, and `status: ok`. If the TLS check fails, inspect the proxy logs with `docker compose -f compose.https.yml -p eventsaathi-round3-https logs --tail 100 proxy`. Confirm that the laptop still owns `192.168.0.111`, the certificate has the matching IP SAN, and Windows trusts the mkcert CA. Keep TCP 443 limited to the trusted LAN and leave public port forwarding disabled.

On the phone, connect to the same trusted Wi-Fi and open `https://192.168.0.111` in Android Chrome. Verify the browser accepts the certificate without a warning. If the review device needs CA installation, use the mkcert `rootCA.pem` that issued this certificate. Keep `rootCA-key.pem` and the server private key off the phone. Sign in as a team member, open the same authorized event on the laptop as manager, and confirm a task while watching the manager dashboard synchronize. Check microphone permission and typed fallback on the same HTTPS origin. [mkcert mobile trust](https://github.com/FiloSottile/mkcert#mobile-devices)

### Physical Android acceptance reported by the reviewer

The final physical review used private HTTPS at `https://192.168.0.111`, with an Android team member and a laptop manager. The reviewer verified the language picker and microphone separation, desktop task-board arrow alignment, silence recovery and physical Android keyboard accessibility. “टास्क कंप्लीट करो” requested a task name, “एंट्रेंस डेकोरेशन” selected the task and requested confirmation, and “हां कर दो” completed it. The update synchronized to the laptop manager dashboard, which showed **2 total tasks, 0 open, 2 completed and 100% progress**.

| Physical assistant query | Result |
| --- | --- |
| Show Production tasks | Passed |
| शो प्रोडक्शन टास्क | Passed |
| Production team ke tasks batao | Passed |
| Mere tasks batao | Passed |
| Show Hospitality tasks, signed in as a Production member | Passed without unauthorized data disclosure |

Named team queries use the selected event’s aliases. Personal queries include work assigned directly to the member and unassigned work for their team. Read-only queries leave a pending confirmation in place.

Use ``exec`` in the running HTTPS backend for first-time setup on an empty database. A separate Compose ``run`` container can try to claim the backend's fixed IP. The existing review database already has its manager.

```powershell
docker compose -f compose.https.yml -p eventsaathi-round3-https exec eventsaathi python -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
```

If a review phone needs CA trust, locate the issuing ``rootCA.pem`` with ``mkcert -CAROOT`` on the laptop and transfer only that public certificate. In Android settings, find **Encryption and credentials → Install a certificate → CA certificate** under **Security and privacy**. Menu names vary by device. Select the expected review CA and verify that Android Chrome opens ``https://192.168.0.111`` without a warning. After testing, return to **Encryption and credentials → User credentials**, or the user tab of **Trusted credentials**, and remove only this test CA. Use ``mkcert -uninstall`` on Windows only when the selected CA is no longer needed by local projects. Keep the CA and server private keys off the phone. [Android certificate settings](https://support.google.com/pixelphone/answer/2844832), [mkcert mobile trust](https://github.com/FiloSottile/mkcert#mobile-devices), [mkcert uninstall option](https://github.com/FiloSottile/mkcert/blob/master/main.go)

### Change the LAN IP and reissue the server certificate

Check the laptop’s Wi-Fi or Ethernet IPv4 address with `ipconfig`. Use the address reachable from the phone on the same trusted LAN. Update both HTTPS variables and issue a fresh server certificate with the new IP in its SAN. Keep the existing CA. Windows and Android can continue using their current CA trust as long as that CA signs the replacement. Verify that `mkcert -CAROOT` points to the original CA directory. If needed, set `$env:CAROOT` to that directory on the issuing laptop. [mkcert flags and CA selection](https://github.com/FiloSottile/mkcert#advanced-topics)

Run from the repository root. Use a new directory outside the checkout, with access restricted to the operator and Docker Desktop. Keeping the previous server files allows reuse if the old IP becomes available again.

```powershell
$lanIp = Read-Host 'Laptop LAN IPv4 address reachable from Android'
$caDir = (mkcert -CAROOT).Trim()
foreach ($file in 'rootCA.pem', 'rootCA-key.pem') {
    if (-not (Test-Path -LiteralPath (Join-Path $caDir $file) -PathType Leaf)) {
        throw 'The original mkcert CA and signing key are required'
    }
}
docker volume inspect eventsaathi-round3-https_eventsaathi-https-data --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Expected HTTPS database volume not found' }

$tlsDir = Read-Host 'New absolute certificate directory outside the repository'
$tlsDir = (New-Item -ItemType Directory -Path $tlsDir -ErrorAction Stop).FullName
mkcert -cert-file (Join-Path $tlsDir 'fullchain.pem') -key-file (Join-Path $tlsDir 'privkey.pem') $lanIp
if ($LASTEXITCODE -ne 0) { throw 'Server certificate generation failed' }

$env:EVENTSAATHI_HTTPS_HOST = $lanIp
$env:EVENTSAATHI_HTTPS_BIND = $lanIp
$env:EVENTSAATHI_TLS_DIR = $tlsDir
docker compose -f compose.https.yml -p eventsaathi-round3-https config --quiet
if ($LASTEXITCODE -ne 0) { throw 'HTTPS Compose configuration failed validation' }
docker compose -f compose.https.yml -p eventsaathi-round3-https up -d --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'HTTPS review project did not start' }
Invoke-RestMethod -Uri "https://$lanIp/api/health" -ErrorAction Stop
```

The new LAN IP changes the browser origin. Open the new HTTPS URL on both devices, verify the browser shows no certificate warning, then sign in and grant the microphone permission for that origin when prompted. The existing HTTPS project keeps its database volume. Keep the CA signing key separate from the mounted server directory. Restrict TCP 443 to the trusted demo network and keep public port forwarding disabled.

### Rebuild the two existing review projects

Run in Windows PowerShell. The volume checks guard against accidentally starting on empty databases.

```powershell
# Run from the EventSaathi repository root.
$env:EVENTSAATHI_PORT = '3001'
$env:EVENTSAATHI_AUTH_MODE = 'localhost'
docker volume inspect eventsaathi-round3-review_eventsaathi-data --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Local review volume not found' }
docker compose -p eventsaathi-round3-review up --build -d --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'Local review startup failed' }
Invoke-RestMethod -Uri 'http://localhost:3001/api/health' -ErrorAction Stop

$env:EVENTSAATHI_HTTPS_HOST = '192.168.0.111'
$env:EVENTSAATHI_HTTPS_BIND = '192.168.0.111'
$env:EVENTSAATHI_TLS_DIR = (Resolve-Path -LiteralPath (Read-Host 'Existing directory containing fullchain.pem and privkey.pem') -ErrorAction Stop).Path
docker volume inspect eventsaathi-round3-https_eventsaathi-https-data --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'HTTPS review volume not found' }
docker compose -f compose.https.yml -p eventsaathi-round3-https up --build -d --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'HTTPS review startup failed' }
Invoke-RestMethod -Uri 'https://192.168.0.111/api/health' -ErrorAction Stop
```

## SQLite backup and recovery

Run the snapshot command in the existing backend with ``exec``. Save the verified copy outside the checkout and restrict access.

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$archive = "/tmp/eventsaathi-$stamp.sqlite3"
docker compose -f compose.https.yml -p eventsaathi-round3-https exec -T eventsaathi python -m backend.migrate /data/eventsaathi.sqlite3 $archive
if ($LASTEXITCODE -ne 0) { throw 'SQLite snapshot failed' }
docker compose -f compose.https.yml -p eventsaathi-round3-https cp "eventsaathi:$($archive)" "C:\Private\Backups\eventsaathi-$stamp.sqlite3"
```

Restore through a temporary container with networking disabled. The command uses the running backend's image, a read-only backup mount, and a fresh volume. It clears sessions only in the restored copy.

```powershell
$backupDir = 'C:\Private\Backups'
$backupName = 'eventsaathi-YYYYMMDD-HHMMSS.sqlite3'
$restoreProject = 'eventsaathi-phase5-restore'
$restoreVolume = "$($restoreProject)_eventsaathi-https-data"
if (-not (Test-Path -LiteralPath (Join-Path $backupDir $backupName) -PathType Leaf)) { throw 'Backup file not found' }
$container = docker compose -f compose.https.yml -p eventsaathi-round3-https ps -q eventsaathi
if ($LASTEXITCODE -ne 0 -or -not $container) { throw 'Running HTTPS backend not found' }
$imageId = docker inspect --format '{{.Image}}' $container
if ($LASTEXITCODE -ne 0 -or -not $imageId) { throw 'Backend image not found' }
$volumes = docker volume ls --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Could not list volumes' }
if ($volumes -contains $restoreVolume) { throw 'Choose a new restore project and volume name' }
docker volume create --label "com.docker.compose.project=$restoreProject" --label "com.docker.compose.volume=eventsaathi-https-data" $restoreVolume
if ($LASTEXITCODE -ne 0) { throw 'Could not create restore volume' }
docker run --rm --network none --user 0 --entrypoint python --mount "type=bind,source=$backupDir,target=/backups,readonly" --mount "type=volume,source=$restoreVolume,target=/data" $imageId -c "import os,sqlite3,sys; from backend.migrate import create_migrated_copy; path='/data/eventsaathi.sqlite3'; create_migrated_copy(sys.argv[1],path); db=sqlite3.connect(path); db.execute('PRAGMA foreign_keys=ON'); db.execute('DELETE FROM auth_sessions'); db.commit(); db.close(); os.chown('/data',10001,10001); os.chown(path,10001,10001)" "/backups/$backupName"
if ($LASTEXITCODE -ne 0) { throw 'Restore failed. Keep the new volume for inspection.' }
```

For a later cutover on the same subnet and port, take down the original HTTPS project without removing volumes to release its Docker network and listener. Start the restore project with Compose and the same certificate settings, verify event and task counts, and sign in again. Keep the source volume available for rollback. The localhost review and production database are outside this procedure.

## Manual acceptance

1. Use desktop Chrome, Android Chrome and available iPhone Safari on the private HTTPS deployment. Review 360, 390, 430, 768, 1024 and 1440 CSS pixels. Check keyboard focus, touch targets, dialog scrolling, assistant access and text entry with the keyboard visible.
2. Open the same event as manager on the laptop and member on the phone. Assign and complete a task and watch the other device update. Switch events in one tab and verify the other tab keeps its own event context.
3. Try English, Hindi and Hinglish, confirm a task, cancel another and retry a correction. Deny microphone permission once, retry after restoring it, and complete the workflow through the text transcript. Open a manual task dialog and verify the microphone remains idle.
4. Verify the team member cannot see or edit an unauthorized event. Sign out or allow a session to expire and check that the app returns to sign-in without displaying the old dashboard.

## Reproduce the checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
npm.cmd test
npm.cmd run build
.\.venv\Scripts\python.exe -m scripts.verify_layout
.\.venv\Scripts\python.exe -m scripts.benchmark_dashboard
```

Both scripts use temporary SQLite databases on loopback. The layout runner expects desktop Chrome and Node.js 22 or newer. Set `EVENTSAATHI_CHROME` to override the executable location. The optional `EVENTSAATHI_BROWSER_TEST_NO_SANDBOX=1` is for a disposable fixture inside an already-isolated execution environment. Use normal Chrome sandboxing on a regular desktop.


## Measured dashboard performance

Measured on the Windows development host using real HTTP responses from Uvicorn on loopback and a temporary SQLite database. The isolated event had **8 teams, 50 team members, 200 tasks and 12 concurrent signed-in sessions**. One manager and 11 members each made 25 measured requests per scenario. Warm-up reads are excluded from request latency and body-size samples.

| Dashboard request | Samples | p50 | p95 | Max | Mean response body |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full snapshot, 200 | 300 | 126.12 ms | 234.13 ms | 478.14 ms | 13,551 bytes |
| Unchanged conditional poll, 304 | 300 | 86.56 ms | 178.49 ms | 351.73 ms | 0 bytes |

The unchanged polls still perform authorization, read the scoped snapshot and compute the validator. These measurements describe a concurrent burst on a local workstation. They exclude LAN latency, TLS and container overhead.

## Phase 5.1 automated and deployment verification

- The final Windows PowerShell run passed **188 backend tests**, with one non-blocking Starlette/AnyIO deprecation warning. **29 frontend tests** passed, for **217 automated tests** in total.
- In the restricted Codex sandbox, the earlier full backend run recorded 180 passes and eight failures. All eight were existing SQLite migration tests that received WinError 5 at the hard-link operation. A standalone hard-link probe reproduced the error in that environment. All eight tests passed in the Windows PowerShell run outside the sandbox.
- Coverage includes named and personal task queries, team access, empty results, pending confirmation preservation, event isolation, CSRF, proposal tokens, task versions and synchronization.
- The production Vite build passed. Headless Chrome passed **90 layout checks** across 15 screens and dialog states at 360, 390, 430, 768, 1024 and 1440 px. Added checks cover microphone and language-selector separation, arrow alignment, the long mobile event name, compact navigation, touch targets, distinct assistant states and access to Send after a simulated viewport resize. The independent browser sessions also passed typed confirmation and manual completion synchronization.
- Both Compose configurations passed validation. The physical HTTPS, coordination and accessibility results above come from the final reviewer acceptance on Android and laptop.

## Known limitations

Browser speech recognition varies by browser, device, language and speech-service availability. Use the editable transcript, typed fallback or manual controls when recognition is unavailable or inaccurate. Named task queries support one team at a time. Physical iOS compatibility remains unverified. Use a trusted private network for the live demonstration, with the issuing CA trusted on each device and TCP 443 limited to the review network or devices.

## Changed files

| Area | Files |
| --- | --- |
| Product UI | `index.html`, `src/style.css`, `src/Auth.jsx`, `src/MyEvents.jsx`, `src/main.jsx`, `src/Dashboard.jsx`, `src/Assistant.jsx`, `src/Coordination.jsx` |
| HTTPS deployment | `compose.https.yml`, `deploy/Caddyfile`, `tests/test_https_deployment.py` |
| Measurement and browser checks | `scripts/benchmark_dashboard.py`, `scripts/verify_layout.py`, `scripts/verify_layout.mjs` |
| Documentation | `README.md`, `docs/PHASE5.md` |

Phase 5.1 additionally changes `backend/intent.py`, `backend/parser.py`, `backend/conversation.py`, and `backend/replies.py` for multilingual commands and role guidance. Mobile and assistant polish is in `src/Assistant.jsx`, `src/assistantGuidance.js`, `src/main.jsx`, and `src/style.css`. Regression coverage is in `tests/test_stabilization.py`, `tests/proposals.test.js`, and the two `scripts/verify_layout` files. `README.md` and this guide cover setup, recovery and the physical review.

The final team-query patch changes `backend/intent.py`, `backend/conversation.py`, `backend/event_voice.py`, `backend/voice_routes.py`, `backend/replies.py`, `tests/test_stabilization.py` and this guide. Named queries use the event's registered team names and aliases. Ask for one team at a time.

To repeat the physical query checks, ask for Production tasks in English, Hindi and Hinglish on Android. Ask for a different team's tasks as a member and check that no tasks are returned. Recheck `Mere tasks batao` and submit the same questions through the transcript if the browser misrecognizes them.
