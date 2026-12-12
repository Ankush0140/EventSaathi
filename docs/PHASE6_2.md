# Phase 6.2 — Grand Finale demonstration

**13 December 2026 · Asia/Kolkata · Controlled private LAN only**

Use the tested `round3-development` checkpoint `8dc59fc019d85ec058df04a9de11a14e146340df`. The finale uses its own Compose project, network and database volume. This guide leaves the existing review projects, volumes and certificate files alone. Run each PowerShell block from the EventSaathi checkout, in the same PowerShell session unless indicated otherwise.

## 1. Start the finale deployment

Use Windows Docker Desktop in Linux container mode with Compose 2.24.4 or later. Confirm that the laptop and Android can reach each other on a trusted private network. Allow inbound TCP 8443 only from the demo device or trusted demo subnet. Keep public forwarding disabled. Check that TCP 8443 and Docker subnet `172.30.239.0/28` are free and that the subnet does not overlap the demo LAN or VPN. The override writes outside the checkout and gives the finale its own subnet and HTTPS port so an existing review deployment can stay running. [Compose override rules](https://docs.docker.com/reference/compose-file/merge/)

Prepare an out-of-repository TLS directory containing `fullchain.pem` and `privkey.pem` for the laptop's current LAN IP. Use an existing matching certificate read-only. For a new IP, verify `mkcert -CAROOT` points to the original CA directory and that both `rootCA.pem` and `rootCA-key.pem` are present there. In a **new** restricted TLS directory outside the checkout, run `mkcert -cert-file fullchain.pem -key-file privkey.pem <LAN-IP>`, substituting the actual IPv4 address. Return to the checkout before running startup. [mkcert CA and certificate options](https://github.com/FiloSottile/mkcert#advanced-topics) The cert needs the IP in its SAN. Trust the original CA on Windows and Android, and keep both signing and server private keys off the phone. On Android, use Chrome and check that HTTPS opens without a warning.

```powershell
if ((git branch --show-current) -ne 'round3-development' -or
    (git rev-parse HEAD) -ne '8dc59fc019d85ec058df04a9de11a14e146340df' -or
    (git rev-parse main) -ne 'f185afabda5c1161e80949b6df9a4f9050bc944b') {
    throw 'Checkpoint or branch differs from the accepted finale baseline'
}
docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop and use regular Windows PowerShell' }

$lanIp = (Read-Host 'Laptop private LAN IPv4 address reachable from Android').Trim()
if ($lanIp -notmatch '^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)' -or
    -not (Get-NetIPAddress -AddressFamily IPv4 -IPAddress $lanIp -ErrorAction SilentlyContinue)) {
    throw 'Use an assigned private IPv4 address on this laptop'
}
if (Get-NetTCPConnection -State Listen -LocalPort 8443 -ErrorAction SilentlyContinue) {
    throw 'TCP 8443 already has a listener'
}
$env:EVENTSAATHI_HTTPS_HOST = $lanIp
$env:EVENTSAATHI_HTTPS_BIND = $lanIp
$env:EVENTSAATHI_TLS_DIR = (Resolve-Path -LiteralPath (Read-Host 'Existing TLS directory outside the checkout') -ErrorAction Stop).Path
foreach ($file in 'fullchain.pem', 'privkey.pem') {
    if (-not (Test-Path -LiteralPath (Join-Path $env:EVENTSAATHI_TLS_DIR $file) -PathType Leaf)) {
        throw "Missing $file"
    }
}

$demoProject = 'eventsaathi-finale-lan'
$demoVolume = "${demoProject}_eventsaathi-https-data"
$volumes = docker volume ls --format '{{.Name}}'
if ($LASTEXITCODE -ne 0 -or $volumes -contains $demoVolume) {
    throw 'Expected a fresh finale volume. For a prepared deployment use the resume command below.'
}
$containers = docker ps -aq --filter "label=com.docker.compose.project=$demoProject"
if ($LASTEXITCODE -ne 0 -or $containers) { throw 'Finale project already exists' }

$runDir = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("eventsaathi-finale-" + [guid]::NewGuid())) -ErrorAction Stop).FullName
$demoOverride = Join-Path $runDir 'finale-https.override.yml'
$emptyEnv = (New-Item -ItemType File -Path (Join-Path $runDir 'compose.empty.env') -ErrorAction Stop).FullName
@'
services:
  eventsaathi:
    command: ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "3000", "--proxy-headers", "--forwarded-allow-ips", "172.30.239.2"]
    networks:
      backend:
        ipv4_address: 172.30.239.3
  proxy:
    ports: !override
      - "${EVENTSAATHI_HTTPS_BIND:?Set a private laptop LAN IPv4 address}:8443:443"
    networks:
      backend:
        ipv4_address: 172.30.239.2
networks:
  backend:
    ipam:
      config: !override
        - subnet: 172.30.239.0/28
'@ | Set-Content -LiteralPath $demoOverride -Encoding ascii -ErrorAction Stop

$demo = @('--env-file', $emptyEnv, '-f', 'compose.https.yml', '-f', $demoOverride, '-p', $demoProject)
docker compose @demo config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Finale Compose validation failed' }
docker compose @demo up --build -d --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'Finale startup failed. Inspect only this project with docker compose @demo ps and logs.' }
$demoUrl = "https://${lanIp}:8443"
Write-Output "Finale URL $demoUrl, local run files $runDir"
Invoke-RestMethod "$demoUrl/api/health" -ErrorAction Stop
```

Expect `status: ok`. Open the same URL, including `:8443`, on Android and check `/api/health` there too. Use distinct browser profiles for the finale and any existing review login because cookies can be shared across ports on the same host. Keep the printed `$runDir` path. Run the fresh-volume block only for first setup. In a new PowerShell session, set `$runDir` to that saved directory. Reconstruct `$demoOverride = Join-Path $runDir 'finale-https.override.yml'` and `$emptyEnv = Join-Path $runDir 'compose.empty.env'`. Set the three HTTPS environment variables as above using the current laptop IP and matching certificate directory. Set `$demo = @('--env-file', $emptyEnv, '-f', 'compose.https.yml', '-f', $demoOverride, '-p', 'eventsaathi-finale-lan')`. To resume, run `docker compose @demo up --no-build -d --wait --wait-timeout 120` and verify `https://<LAN-IP>:8443/api/health`.

## 2. Prepare the two accounts and event

| Account | Username | Display name | Access |
| --- | --- | --- | --- |
| Manager | `finale-manager` | Finale Manager | Manager in the finale event |
| Member | `production-executive` | Production Executive | Production member in the finale event |

Bootstrap the manager in the **running finale backend** and enter a unique password at the hidden prompts. Use Docker Compose `exec` so setup uses the running container's fixed IP.

```powershell
docker compose @demo exec eventsaathi python -m backend.setup_manager --db /data/eventsaathi.sqlite3 --username finale-manager --name "Finale Manager"
if ($LASTEXITCODE -ne 0) { throw 'Manager bootstrap did not complete' }
```

1. Sign in on the laptop. In **My Events → Create event**, enter **Marigold Courtyard Wedding**, category **Wedding**, fictional venue **Marigold Courtyard**, city **Pune**, start and end **13 December 2026**, status **Active**, and optionally the description “Fictional Grand Finale demonstration.” EventSaathi uses Kolkata time. A new database also contains a separate built-in sample event. Keep the live dashboard on **Marigold Courtyard Wedding**.
2. Open the new event. In **Teams → Add starter templates**, verify **Production, Decor, Logistics, Hospitality, Entertainment, Operations, Photography, Security**. Production and Hospitality are needed for the access demo.
3. In **Teams → Invite a team member**, choose **Production** and leave **Existing username** blank for the initial enrollment. Generate the code and pass it privately to the Android operator. On Android use the join/enrollment form and create `production-executive` with the display name **Production Executive** and a distinct password. The code is single use and expires after 30 minutes. Never include it or either password in a command, recording, or shared document.
4. On the manager laptop, type `Assign Sound check to the Production team by 3 PM on 13 December 2026.` into **Transcript**. Review and confirm. In **Task board**, use **Complete** on **Sound check** and confirm the manual action. The event must have **exactly one counted task**, with **Sound check** completed. Do not create Entrance decoration during baseline preparation.
5. Under **Itinerary → Add activity**, create these entries for **13 December 2026**. The manager sees all five entries. The Production member sees the two assigned to Production.

| Starts (IST) | Ends (IST) | Activity | Location | Team |
| --- | --- | --- | --- | --- |
| 15:00 | 15:20 | Entrance handover | Courtyard gate | Production |
| 15:30 | 15:50 | Audio rehearsal | Ceremony stage | Entertainment |
| 16:00 | 16:45 | Guest arrival | Welcome pavilion | Hospitality |
| 17:00 | 17:20 | Final production readiness | Ceremony courtyard | Production |
| 18:00 | 18:45 | Wedding ceremony | Ceremony courtyard | Operations |

Keep the separate data-disclosure test out of the finale baseline. In an isolated rehearsal copy or a disposable fixture, create **Marigold Lantern Rehearsal**, import the templates, and confirm a fictional Hospitality task called **Place blue welcome cards**. To reuse the demo member there, issue a Production invite targeted to the existing `production-executive` account and redeem it while signed in. On the separate event the manager should see that Hospitality task and the Production member should receive no task data from `Show Hospitality tasks`. This case passed in a disposable authenticated API fixture.

## 3. Save and verify the baseline snapshot

Take the snapshot **before** the first rehearsal mutation. Check the manager has one completed task and five itinerary entries. Sign out of all finale accounts before snapshotting so the copied database carries no active browser sessions. Keep the backup in a restricted directory outside the checkout because it contains password hashes. The migration utility reads the database with SQLite's backup API and verifies the copy inside the existing backend. The host copy is checked again read-only. The reviewer found the existing task #7 saved as **sound check**. Keep that title and task ID in the live database. The verifier accepts capitalization differences only, and still requires exactly one undeleted, completed Production task.

```powershell
$backupDir = (Resolve-Path -LiteralPath (Read-Host 'Existing private backup directory outside the checkout') -ErrorAction Stop).Path
$stamp = Get-Date -Format 'yyyyMMddHHmmss'
$backupName = "eventsaathi-finale-baseline-$stamp.sqlite3"
$containerCopy = "/tmp/$backupName"
$hostSnapshot = Join-Path $backupDir $backupName
if (Test-Path -LiteralPath $hostSnapshot) { throw 'Snapshot destination already exists' }

$backendContainers = @(docker ps -q --filter 'label=com.docker.compose.project=eventsaathi-finale-lan' --filter 'label=com.docker.compose.service=eventsaathi')
if ($LASTEXITCODE -ne 0 -or $backendContainers.Count -ne 1) { throw 'Expected one running finale backend' }
$backendContainer = $backendContainers[0]
$inspectionJson = docker inspect $backendContainer
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the finale backend' }
$inspection = @($inspectionJson | ConvertFrom-Json)[0]
$sourceMount = @($inspection.Mounts | Where-Object { $_.Destination -eq '/data' })
if ($sourceMount.Count -ne 1 -or $sourceMount[0].Name -ne 'eventsaathi-finale-lan_eventsaathi-https-data') {
    throw 'Unexpected finale database volume'
}
$demoImage = $inspection.Image
if ($demoImage -notmatch '^sha256:[0-9a-f]{64}$') { throw 'Finale image lookup failed' }

docker exec $backendContainer python -m backend.migrate /data/eventsaathi.sqlite3 $containerCopy
if ($LASTEXITCODE -ne 0) { throw 'Verified SQLite copy failed' }
docker cp "${backendContainer}:$containerCopy" $hostSnapshot
if ($LASTEXITCODE -ne 0) { throw 'Snapshot export failed' }

$verifySnapshot = @'
import sqlite3, sys
db = sqlite3.connect(f'file:/snapshot/{sys.argv[1]}?mode=ro&immutable=1', uri=True)
assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
assert not db.execute('PRAGMA foreign_key_check').fetchall()
events = db.execute('SELECT id, event_date, time_zone FROM events WHERE name=?',
                    ('Marigold Courtyard Wedding',)).fetchall()
assert len(events) == 1 and events[0][1:] == ('2026-12-13', 'Asia/Kolkata'), events
event_id = events[0][0]
tasks = db.execute('SELECT title,status,assigned_team_id FROM tasks WHERE event_id=? AND deleted_at IS NULL',
                   (event_id,)).fetchall()
assert len(tasks) == 1, 'Expected exactly one undeleted finale task'
title, status, team_id = tasks[0]
assert (title.casefold(), status, team_id) == ('sound check','completed','production'), 'Incorrect baseline task'
assert db.execute('''
    SELECT title, starts_at, team_id FROM itinerary_items
    WHERE event_id=? AND removed_at IS NULL ORDER BY starts_at
''', (event_id,)).fetchall() == [
    ('Entrance handover','2026-12-13T15:00:00+05:30','production'),
    ('Audio rehearsal','2026-12-13T15:30:00+05:30','entertainment'),
    ('Guest arrival','2026-12-13T16:00:00+05:30','hospitality'),
    ('Final production readiness','2026-12-13T17:00:00+05:30','production'),
    ('Wedding ceremony','2026-12-13T18:00:00+05:30','operations'),
]
assert db.execute('''
    SELECT u.username,u.display_name,m.role,m.team_id
    FROM event_memberships m JOIN users u ON u.id=m.user_id
    WHERE m.event_id=? AND m.revoked_at IS NULL AND u.disabled_at IS NULL
    ORDER BY u.username
''', (event_id,)).fetchall() == [
    ('finale-manager','Finale Manager','manager',None),
    ('production-executive','Production Executive','member','production'),
]
assert {name for (name,) in db.execute('SELECT id FROM teams WHERE event_id=?',(event_id,))} == {
    'production','decor','logistics','hospitality','entertainment','operations','photography','security'}
assert db.execute('''
    SELECT COUNT(*) FROM auth_sessions
    WHERE revoked_at IS NULL AND julianday(expires_at) > julianday('now')
''').fetchone()[0] == 0, 'Sign out all active finale sessions before taking the snapshot'
print('Verified finale baseline: one completed task, eight teams, five itinerary items, two role-scoped accounts, no active sessions')
'@
docker run --pull never --network none --entrypoint python --mount "type=bind,source=$backupDir,target=/snapshot,readonly" $demoImage -c $verifySnapshot $backupName
if ($LASTEXITCODE -ne 0) { throw 'Exported snapshot failed verification' }

$backupHash = (Get-FileHash -LiteralPath $hostSnapshot -Algorithm SHA256 -ErrorAction Stop).Hash
docker image tag $demoImage eventsaathi-finale-baseline:8dc59fc
if ($LASTEXITCODE -ne 0) { throw 'Local image tag could not be saved' }
$pinnedImage = docker image inspect --format '{{.Id}}' eventsaathi-finale-baseline:8dc59fc
if ($LASTEXITCODE -ne 0 -or $pinnedImage -ne $demoImage) { throw 'Pinned image ID did not match the running backend' }
$backupHash | Set-Content -LiteralPath "$hostSnapshot.sha256" -Encoding ascii -ErrorAction Stop
$pinnedImage | Set-Content -LiteralPath "$hostSnapshot.image-id" -Encoding ascii -ErrorAction Stop
Write-Output "Verified snapshot $hostSnapshot"
Write-Output "SHA256 $backupHash"
Write-Output "Backend image $pinnedImage"
```

Keep the checksum and image-ID sidecars alongside the restricted snapshot. The database contains the two accounts and their password hashes. Store the passwords separately. Do not copy an active browser profile. Keep the protected local image tag on the same Docker Desktop engine for offline rehearsal.

## 4. Rehearse with a fresh restore or fall back to localhost

Use a fresh volume for each rehearsal, including the offline two-session fallback. Choose **local** for the laptop-only rehearsal or **https** for a separate physical rehearsal on port 8444. The HTTPS rehearsal uses the same trusted LAN certificate and its own Docker subnet. Confirm that `172.30.237.0/28` and TCP 8444 are free before that option. This procedure never targets or overwrites the HTTPS demo, production, or review volumes. If a step fails, keep the new volume for inspection and use a new name for the next attempt. The restore block prompts for the verified snapshot when run in a fresh shell. Choose **local** first to have a fallback that works independently of the laptop's Wi-Fi IP. HTTPS mode also needs the saved finale override and the current three HTTPS variables from Section 1.

```powershell
if (-not $hostSnapshot) {
    $hostSnapshot = (Resolve-Path -LiteralPath (Read-Host 'Full path to verified baseline .sqlite3 file') -ErrorAction Stop).Path
}
$backupDir = [System.IO.Path]::GetDirectoryName($hostSnapshot)
$backupName = [System.IO.Path]::GetFileName($hostSnapshot)
$runDir = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("eventsaathi-restore-" + [guid]::NewGuid())) -ErrorAction Stop).FullName
$emptyEnv = (New-Item -ItemType File -Path (Join-Path $runDir 'compose.empty.env') -ErrorAction Stop).FullName
$expectedHash = (Get-Content -LiteralPath "$hostSnapshot.sha256" -ErrorAction Stop).Trim()
if ((Get-FileHash -LiteralPath $hostSnapshot -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expectedHash) {
    throw 'Baseline checksum mismatch'
}
$localImage = 'eventsaathi-finale-baseline:8dc59fc'
$expectedImage = (Get-Content -LiteralPath "$hostSnapshot.image-id" -ErrorAction Stop).Trim()
$actualImage = docker image inspect --format '{{.Id}}' $localImage
if ($LASTEXITCODE -ne 0 -or $expectedImage -notmatch '^sha256:[0-9a-f]{64}$' -or $actualImage -ne $expectedImage) {
    throw 'The local image does not match the snapshot image ID'
}

$mode = (Read-Host 'Rehearsal mode [local/https, default local]').Trim().ToLowerInvariant()
if (-not $mode) { $mode = 'local' }
if ($mode -notin @('local', 'https')) { throw 'Choose local or https' }
if ($mode -eq 'https') {
    if (-not $demoOverride -or -not (Test-Path -LiteralPath $demoOverride -PathType Leaf) -or
        -not $env:EVENTSAATHI_TLS_DIR -or -not $env:EVENTSAATHI_HTTPS_BIND -or
        $env:EVENTSAATHI_HTTPS_HOST -ne $env:EVENTSAATHI_HTTPS_BIND) {
        throw 'Load the finale HTTPS override and matching host, bind and TLS directory from Section 1'
    }
    $rehearsalPort = 8444
} else {
    $portInput = Read-Host 'Free loopback port [3306]'
    if (-not $portInput) { $portInput = '3306' }
    $rehearsalPort = 0
    if (-not [int]::TryParse($portInput, [ref]$rehearsalPort) -or $rehearsalPort -lt 1 -or $rehearsalPort -gt 65535) {
        throw 'Enter a valid TCP port number'
    }
}
if (Get-NetTCPConnection -State Listen -LocalPort $rehearsalPort -ErrorAction SilentlyContinue) {
    throw "TCP $rehearsalPort already has a listener"
}
$rehearsalProject = "eventsaathi-finale-$mode-rehearsal-" + (Get-Date -Format 'yyyyMMddHHmmss')
$volumeKey = if ($mode -eq 'https') { 'eventsaathi-https-data' } else { 'eventsaathi-data' }
$rehearsalVolume = "${rehearsalProject}_$volumeKey"
$volumes = docker volume ls --format '{{.Name}}'
if ($LASTEXITCODE -ne 0 -or $volumes -contains $rehearsalVolume) { throw 'Use a new rehearsal volume' }
$containers = docker ps -aq --filter "label=com.docker.compose.project=$rehearsalProject"
if ($LASTEXITCODE -ne 0 -or $containers) { throw 'Use a new rehearsal project' }
$imageOverride = Join-Path $runDir "$rehearsalProject.image.yml"
@'
services:
  eventsaathi:
    image: eventsaathi-finale-baseline:8dc59fc
    pull_policy: never
'@ | Set-Content -LiteralPath $imageOverride -Encoding ascii -ErrorAction Stop
if ($mode -eq 'https') {
    $netOverride = Join-Path $runDir "$rehearsalProject.https.yml"
    $template = Get-Content -LiteralPath $demoOverride -Raw -ErrorAction Stop
    $template.Replace('172.30.239.', '172.30.237.').Replace(':8443:443', ':8444:443') |
        Set-Content -LiteralPath $netOverride -Encoding ascii -ErrorAction Stop
    $rehearsal = @('--env-file', $emptyEnv, '-f', 'compose.https.yml', '-f', $netOverride, '-f', $imageOverride, '-p', $rehearsalProject)
    $rehearsalUrl = "https://${env:EVENTSAATHI_HTTPS_BIND}:8444"
} else {
    $env:EVENTSAATHI_PORT = [string]$rehearsalPort
    $env:EVENTSAATHI_AUTH_MODE = 'localhost'
    $rehearsal = @('--env-file', $emptyEnv, '-f', 'docker-compose.yml', '-f', $imageOverride, '-p', $rehearsalProject)
    $rehearsalUrl = "http://localhost:$env:EVENTSAATHI_PORT"
}
$resolved = docker compose @rehearsal config --format json
if ($LASTEXITCODE -ne 0) { throw 'Rehearsal configuration failed' }
$config = $resolved | ConvertFrom-Json
$configuredVolume = $config.volumes.PSObject.Properties[$volumeKey].Value
$dataMount = @($config.services.eventsaathi.volumes | Where-Object { $_.target -eq '/data' })
if ($config.name -ne $rehearsalProject -or $configuredVolume.name -ne $rehearsalVolume -or
    $dataMount.Count -ne 1 -or $dataMount[0].source -ne $volumeKey) {
    throw 'Rehearsal project or data mount does not match the new volume'
}
docker volume create --label "com.docker.compose.project=$rehearsalProject" --label "com.docker.compose.volume=$volumeKey" $rehearsalVolume
if ($LASTEXITCODE -ne 0) { throw 'Creating the isolated rehearsal volume failed' }

$restore = @'
import os, sys
from backend.migrate import create_migrated_copy
output = create_migrated_copy('/snapshot/' + sys.argv[1], '/data/eventsaathi.sqlite3')
os.chown('/data', 10001, 10001)
os.chown(output, 10001, 10001)
print('Verified restore into the new rehearsal volume')
'@
docker run --pull never --network none --user 0 --entrypoint python --mount "type=bind,source=$backupDir,target=/snapshot,readonly" --mount "type=volume,source=$rehearsalVolume,target=/data" $expectedImage -c $restore $backupName
if ($LASTEXITCODE -ne 0) { throw 'Restore failed. Keep the newly created volume for inspection.' }

docker compose @rehearsal up --no-build --pull never -d --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'Rehearsal startup failed' }
Write-Output "Rehearsal URL $rehearsalUrl"
Invoke-RestMethod "$rehearsalUrl/api/health" -ErrorAction Stop
```

For localhost, use two distinct browser profiles at the rehearsal URL, one for each account. Two private windows in the same browser profile may share cookies. For HTTPS rehearsal, open the printed URL on the laptop and Android, restrict inbound TCP 8444 to the trusted demo device or subnet, and use separate browser profiles from the live finale. Confirm the one-task baseline before mutating the rehearsal copy. A copied baseline restores both accounts. Sign in normally. Keep a ready localhost rehearsal on a fresh volume as the fallback.

### If the finale network changes

Use the [Phase 6.3 recovery helper](PHASE6_3.md) for the next network transition. The block below records the manual procedure used during Phase 6.2.

The reviewer recovered the finale on the personal hotspot at `https://10.164.50.125:8443`. If the same IP and certificate still work, leave the running deployment in place. If the IP changes at the venue, first use the ready localhost rehearsal to continue. In a **new** restricted directory, issue a server certificate for the new private IP with the existing mkcert CA as in Section 1. Keep the old certificate directory. Reconstruct the existing finale Compose arguments and update both HTTPS variables and the TLS directory. Use the same project and verify the existing volume before any recovery. Run this only for an actual network change and with operator approval. Compose may replace containers for the host-binding change, while retaining the named volume.

```powershell
$lanIp = (Read-Host 'New private laptop IPv4 address').Trim()
if ($lanIp -notmatch '^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)' -or
    -not (Get-NetIPAddress -AddressFamily IPv4 -IPAddress $lanIp -ErrorAction SilentlyContinue)) {
    throw 'Use an assigned private IPv4 address on this laptop'
}
$env:EVENTSAATHI_HTTPS_HOST = $lanIp
$env:EVENTSAATHI_HTTPS_BIND = $lanIp
$env:EVENTSAATHI_TLS_DIR = (Resolve-Path -LiteralPath (Read-Host 'New TLS directory with matching certificate') -ErrorAction Stop).Path
foreach ($file in 'fullchain.pem', 'privkey.pem') {
    if (-not (Test-Path -LiteralPath (Join-Path $env:EVENTSAATHI_TLS_DIR $file) -PathType Leaf)) {
        throw "Missing $file"
    }
}
$runDir = (Resolve-Path -LiteralPath (Read-Host 'Saved original finale run-files directory') -ErrorAction Stop).Path
$demoOverride = Join-Path $runDir 'finale-https.override.yml'
$emptyEnv = Join-Path $runDir 'compose.empty.env'
$demo = @('--env-file', $emptyEnv, '-f', 'compose.https.yml', '-f', $demoOverride, '-p', 'eventsaathi-finale-lan')
docker volume inspect eventsaathi-finale-lan_eventsaathi-https-data --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Existing finale database volume missing' }
docker compose @demo config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Finale configuration failed' }
docker compose @demo up -d --no-build --pull never --wait --wait-timeout 120
if ($LASTEXITCODE -ne 0) { throw 'Finale recovery failed. Continue on localhost.' }
Invoke-RestMethod "https://${lanIp}:8443/api/health" -ErrorAction Stop
```

Check health on Android and sign in on the new origin. Verify the baseline before retrying any interrupted action. Keep the hotspot private and the port restricted to the demo network. Use the localhost copy if the IP, CA trust, or device route is still unresolved.

## 5. Run the jury sequence

The exact manager transcript below passed with the correct title, event, team and **`2026-12-13T17:00:00+05:30`** deadline. The exact original Devanagari title alone did not resolve the saved English title in the finale fixture. Use the verified replacement in step 4. The application parser was left untouched.

1. **Manager, Hinglish:** “Entrance decoration production team ko assign karo, 13 December 2026 shaam 5 baje tak.” Read the proposal and say **Haan** or tap **Confirm**.
2. **Android Production member:** “शो प्रोडक्शन टास्क” and “Mere tasks batao”. Check that **Entrance decoration** is Pending and **Sound check** is Completed.
3. **Android:** “टास्क कंप्लीट करो”. Wait for the assistant to ask for the task name.
4. **Android:** Reply **Entrance decoration** as saved. If the browser transcribes “एंट्रेंस डेकोरेशन”, edit the transcript to **Entrance decoration** and send it while the clarification is still active. Review the task proposal, then say **हां कर दो** or tap **Confirm**.
5. Keep the manager dashboard visible. Allow one five-second poll for the task status and progress to update.
6. Optional **Show Hospitality tasks** on Android should show no accessible task data. On the finale event this illustrates the role boundary. Use the separate fictional rehearsal event when demonstrating that an existing Hospitality task is withheld. Optional **आज का शेड्यूल बताओ** returns today's actual Kolkata itinerary. Before 13 December IST, use the Itinerary screen for this event instead.

| Checkpoint | Total | Pending | Completed | Manager progress |
| --- | ---: | ---: | ---: | ---: |
| Before the live command | 1 | 0 | 1 | 100% |
| After the manager assignment | 2 | 1 | 1 | 50% |
| After Android completion | 2 | 0 | 2 | 100% |

**Fallbacks**

- If recognition or internet fails while the LAN still works, use the typed Transcript for task creation and on-screen confirmation. Use the manual **Complete** action from **My Tasks** on Android if needed.
- If the LAN becomes unavailable, open the prepared localhost rehearsal in two independent profiles and continue the same sequence from its baseline. If switching networks, check the new IP, issue a server certificate in a new directory with the original CA if needed, update the HTTPS host and bind in the finale configuration, and verify HTTPS on both devices before returning to live operation.
- Keep the browser on the confirmed private HTTPS origin. For voice, the speech service, locale and microphone permission are browser-dependent. Physical iOS compatibility remains unverified.

## 6. Acceptance record

| Status | Evidence |
| --- | --- |
| **Passed — reviewer, Windows** | Docker Desktop Engine 29.1.3 ran successfully. The dedicated finale Compose project built and started, its backend and HTTPS proxy passed startup checks, and it created a dedicated database volume. |
| **Passed — reviewer, laptop and physical Android** | Chrome reached private HTTPS on port 8443 without certificate warnings. API health passed from both devices. |
| **Passed — reviewer, accounts and event** | Finale Manager was created, Marigold Courtyard Wedding was created for 13 December 2026, all eight starter departments were added, and Production Executive enrolled on Android. The reviewer reported 10 out of 10 account, event and role-based access checks passed. |
| **Passed — disposable fixture and configuration checks** | Authenticated API verification covered both roles, the exact manager transcript, the corrected completion sequence, team-filtered itinerary, the full dashboard progression and an existing Hospitality task withheld from a Production member in a separate event. The snapshot verifier passed on a disposable SQLite copy after sign-out. Finale HTTPS, HTTPS rehearsal and localhost rehearsal Compose configurations validated. |
| **Passed — reviewer, hotspot recovery (8/8)** | The laptop moved from Wi-Fi at 172.16.112.126 to a personal hotspot at 10.164.50.125. Both containers had stopped with exit code 255. The reviewer reissued the IP certificate with the existing mkcert CA and recovered the same project with `--no-build --pull never`. Both containers became healthy, HTTPS health returned `ok`, and the volume was preserved. Laptop and Android recovery checks passed. |
| **Passed — reviewer, manual task baseline** | The English typed command identified the correct task, team, event and deadline. Hindi confirmation was recognized. Existing task #7 (`sound check`) prevented a duplicate, so fresh creation was not retested. Android showed the pending task. Laptop manual completion was confirmed and synchronized to Android. Final manager count was 1 total, 0 pending, 1 complete, 0 overdue and 100%. |
| **Passed — reviewer, itinerary (12/12)** | Five activities for 13 December 2026 had the planned titles, times, locations and teams. The manager saw all five in chronological order. Android Production Executive saw exactly the two Production activities. Other departments' activities stayed hidden. Synchronization passed, progress stayed at 100%, and no issues were reported. |
| **Passed — reviewer, baseline backup (10/10)** | The actual finale snapshot, SHA256 checksum and backend image pin were verified. Backup artifacts are stored outside the checkout. |
| **Passed — reviewer, isolated localhost restore (11/11)** | Restoration to a separate localhost project and volume passed, including re-verification of the original finale deployment. |
| **Passed — reviewer, simultaneous deployments (5/5)** | Both API health endpoints returned `ok`. Laptop and Android Chrome accepted private HTTPS without certificate warnings. Windows curl reported `CRYPT_E_NO_REVOCATION_CHECK`, while `Invoke-RestMethod` and both browsers passed. The original finale baseline remained unchanged. |
| **Pending — physical mentor rehearsal** | On the finale laptop and Android, run the physical voice and synchronization sequence, then run the off-script, access-boundary and failure cases below. Fresh-task voice on the finale devices, campus Wi-Fi reachability, and physical iOS remain unverified. |

Record each remaining check with the date and IST time, deployment mode, browser, input mode, and **pass**, **fail**, or **blocked**. Record an observed result in addition to the expected result. Keep private URLs, credentials, enrollment codes, and session details out of shared evidence.

## 7. Evaluation priorities

The organizer rules below were reported by the reviewer. Round 3 continues the Round 2 prototype. Development, testing, bug fixes and GitHub commits before the finale are permitted. AI coding assistants and third-party APIs are allowed. Docker Compose is optional and local working prototypes are accepted. The venue build sprint lasts five hours. Capture the final submission requirements during the opening keynote before planning any packaging or submission work.

| Mentor criterion | Evidence to show |
| --- | --- |
| **Build depth · 50%** | Show one complete chain from voice assignment and confirmation to role-scoped delivery, member completion, notification and the manager progress update. Use the separate test event to show that an existing restricted task stays hidden. |
| **Live reliability, including independent off-script testing · 20%** | Give the mentor independent control of a rehearsal copy. Show clarification, safe cancellation and recovery with the same task counts. Keep the verified localhost fallback ready. |
| **Voice-first flow · 15%** | Start with a real spoken command. Let the mentor vary language or phrasing. Show the editable transcript and proposal review before confirming. |
| **User fit for voice · 15%** | Put the crew member on Android and the manager on the laptop. Show how a crew member checks and completes work while moving around an event, with typed or manual controls available when the venue is noisy. |

| Top 15 jury criterion | Evidence to prepare |
| --- | --- |
| **Problem and market opportunity · 25%** | Tell one concrete story about assignment and status handoffs between event managers and on-site teams. Label any market sizing or demand claim as a hypothesis unless supported by evidence. |
| **Competitive edge and adoption potential · 25%** | Compare the workflow with a manual chat handoff or a generic task board. Demonstrate multilingual input, confirmation, role-scoped views and browser-based onboarding. Use observed steps or rehearsal results for comparative claims. |
| **Technical depth and relevance · 25%** | Explain the authenticated write path, transcript and confirmation handling, event/team authorization, SQLite persistence and dashboard synchronization. |
| **Risks and challenges · 25%** | Show microphone recovery, title matching limits, internet and LAN failure handling, and the private-only deployment boundary. Distinguish mitigation from completed testing. |

## 8. Off-script mentor checklist

Run all write and failure cases on a fresh **rehearsal copy** or a separate fictional event. Keep the primary event at its one-task baseline until the jury demonstration. Rows below are **pending physical tests on the finale setup**. The prior fixture and automated coverage are supporting evidence.

| Priority | Mentor test | Pass condition |
| --- | --- | --- |
| **P0 · language and voice** | Give an unscripted English assignment, a Hindi team or itinerary query, and a Hinglish assignment or completion. Use unique fictional titles and the appropriate role. | Review what the browser heard. Reads stay in scope. Writes show the intended event, team, task and deadline before confirmation. One correct confirmation produces one mutation. |
| **P0 · ambiguity and missing information** | Ask for an assignment with no deadline, then try a deadline of “5 baje” without a period. In the rehearsal event, ask to complete a shared prefix when two task titles match. | Missing information prompts a follow-up. For the clock time, give AM or PM when asked. For task ambiguity, choose the exact title or offered task number. Task counts and status stay unchanged until the resolved proposal is confirmed. |
| **P0 · transcription and cancellation** | Let the mentor phrase a command naturally. If recognition is accurate, deliberately introduce a typo in the editable transcript and review the resulting proposal. Cancel, then submit corrected text. | An incorrect title, team, or deadline is visible before any write. Cancel leaves counts unchanged. A corrected proposal shows the corrected details and requires confirmation. Use the saved English title if the Devanagari rendering of an English task does not match. |
| **P0 · confirmation safety** | Say “Yes” with no active proposal. Cancel a proposal and try confirming it. Confirm a new valid proposal twice. Leave a completion proposal open while another authorized session changes the task, then try the stale proposal. | No mutation follows an absent or cancelled proposal. Duplicate confirmation yields one write at most. Stale confirmation leaves the newer task state intact and the operator can refresh and request a new proposal. |
| **P0 · unauthorized action and event isolation** | In the separate test event, let the manager confirm that the fictional Hospitality task exists. As Production, ask for Hospitality tasks, try editing or deleting a task, and try completing a task outside the member's scope. Separately try opening a manager-supplied event URL for an event the member has not joined. | No restricted task content or event data appears. Protected writes fail and the manager can verify that the underlying tasks stayed unchanged. |
| **P0 · cross-device synchronization** | Assign a fresh task as manager, keep the member dashboard visible, and complete it from Android. Throughout, compare both roles' task and progress views. | Android sees the assignment and the manager sees completion and the progress update after a visible polling cycle. Note observed lag. Confirm the manager sees the completion state if a notification is delayed or dismissed. |
| **P0 · speech and internet failure** | Revoke or deny microphone permission in the rehearsal profile, or remove WAN access while preserving the private LAN. Check that HTTPS health still works on both devices. | The operator completes the workflow by typed Transcript and on-screen confirmation. Manual **Complete** remains usable on Android. Restore permission and WAN access, then retry speech without duplicating the task. |
| **P0 · LAN loss and localhost** | Disconnect the rehearsal phone from Wi-Fi to simulate loss of the private route. Switch to the prepared loopback instance in two separate laptop profiles. | Both roles sign in to the verified local copy and complete the flow. Treat it as a separate snapshot. If returning to private HTTPS, verify health and task state before retrying an interrupted action. If the host IP changed, use a matching certificate in a new directory using the trusted CA. |
| **P1 · venue variability** | Try the rehearsal in room noise and after switching language or moving a browser tab to the background. Reopen the tab and repeat an optional schedule or personal-task query. | The operator can recover with the transcript or manual controls. The visible dashboard refreshes after reconnection and scope remains correct. The schedule query uses the current Kolkata date. |

### Critical readiness gaps

- **Baseline and fallback are the release gates.** The reviewer verified the actual one-task and itinerary baseline. The reviewer verified the actual snapshot, checksum and image pin, isolated restore, and simultaneous localhost fallback. Recheck both health endpoints immediately before the demonstration.
- **Independent voice input is the main unproven mentor path.** Run spontaneous phrases on the actual devices. English-title matching from Devanagari is a confirmed edge case in the fixture. Browser speech may fail with noise, permissions or a missing internet connection. Show a successful handoff to the editable transcript instead of repeatedly retrying the same audio.
- **The finale deployment has passed Wi-Fi and hotspot connectivity checks, including recovery after its IP changed.** Final authorization and confirmation checks need a rehearsal with real restricted fixture data and concurrent sessions. Recheck venue LAN reachability, certificate trust and the fallback before inviting independent testing. Keep the deployment private.

## 9. Five-hour sprint recommendation

This is a proposal for the venue. The opening keynote determines final deliverables. Keep the accepted checkpoint available for rollback and require approval for changes.

| Time from sprint start | Priority and exit check |
| --- | --- |
| **00:00–00:30** | Capture keynote requirements, choose the submission owner, and verify health, account access, the one-task baseline and the prepared localhost copy. If the baseline or restore is incomplete, resolve it before any enhancement. |
| **00:30–01:30** | Run the P0 checklist on the rehearsal copy. Give independent control to a reviewer early. Record exact failing utterances, expected and actual results, permission outcomes and the fallback path. |
| **01:30–03:00** | Fix only the highest-impact reproducible blocker with approval. Prioritize unsafe writes or isolation defects, then failure to finish the same task across devices, then voice ambiguity or title recovery. Keep changes isolated from the stable checkpoint and rerun targeted regressions. Use this time for more off-script rehearsal if no blocker is reproduced. |
| **03:00–04:00** | Rehearse the candidate from a fresh isolated copy, including the network and speech fallbacks. Run impacted regression checks and the full suite where possible. Use the accepted checkpoint if the candidate cannot pass the P0 gates. |
| **04:00–05:00** | Freeze the demonstration instance, confirm the jury story against all four criteria, collect safe evidence, and package only what the keynote requires. Reserve the last minutes for a complete dry run and submission checks. |
