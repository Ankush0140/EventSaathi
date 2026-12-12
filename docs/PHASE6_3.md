# Phase 6.3 — Portable finale network recovery

**Use the existing deployment when healthy.** The reviewer verified private HTTPS on the personal hotspot at `https://10.164.50.125:8443` and the separate laptop fallback at `http://localhost:3306`. Both are working from the same verified baseline. The helper targets only the existing finale project and its existing volume. Its fallback mode checks the already prepared local copy. The two databases are independent and do not sync.

| Deployment | Compose project | Database volume |
| --- | --- | --- |
| Private HTTPS | `eventsaathi-finale-lan` | `eventsaathi-finale-lan_eventsaathi-https-data` |
| Localhost fallback | `eventsaathi-finale-local-rehearsal-20261212215821` | `eventsaathi-finale-local-rehearsal-20261212215821_eventsaathi-data` |

Use the original finale run-files directory with `finale-https.override.yml` and `compose.empty.env`. Keep the verified snapshot, its SHA256 and its `.image-id` sidecar in the private backup directory. The helper reads the sidecar and compares the exact ID with the running or stopped backend and the local image Compose would start. It also verifies the locally cached proxy image against the existing proxy. It does not mount, restore or alter the snapshot. Keep the original CA and all existing server certificates.

## 1. Run diagnostics first

Open Windows PowerShell from the EventSaathi checkout. Docker Desktop must use its local Linux engine. Node.js is required for certificate preflight. mkcert is needed only if a matching, valid certificate cannot be reused. If Windows PowerShell blocks local scripts, use PowerShell 7 if it is already installed and permitted, or follow the machine's approved script-signing policy. Keep certificate verification enabled in either shell.

```powershell
& .\scripts\Recover-Finale.ps1
Invoke-RestMethod -Uri 'https://10.164.50.125:8443/api/health' -ErrorAction Stop
Invoke-RestMethod -Uri 'http://localhost:3306/api/health' -ErrorAction Stop
```

The default mode lists connected interfaces with private IPv4 addresses and checks the existing volume identities and health endpoints. If both endpoints work, leave the containers and certificates alone. The Wi-Fi and hotspot addresses may differ. Select a trusted interface explicitly. Docker, VPN and virtual adapters can also have private IPs.

If Windows curl reports `CRYPT_E_NO_REVOCATION_CHECK`, use the documented `Invoke-RestMethod` check and the browsers without skipping certificate verification. The reviewer saw this curl error while PowerShell and both browsers accepted HTTPS. If PowerShell or Android Chrome also fails, check the new IP, certificate SAN, root trust and device clock. Use localhost while investigating.

## 2. Preflight a private address

If campus Wi-Fi blocks phone-to-laptop traffic, prefer the trusted personal hotspot. Avoid exposing the app on public or untrusted networks. The helper does not add firewall rules. Verify that the intended private interface permits the demo device to reach TCP 8443.

```powershell
$ip = (Read-Host 'Private laptop IPv4 from the diagnostic table').Trim()
$network = (Read-Host 'Trusted network (Campus or Hotspot)').Trim()
$run = Read-Host 'Original finale run-files directory'
$ca = Read-Host 'Original mkcert CA directory (find it with mkcert -CAROOT)'
$pin = Read-Host 'Full path to the verified snapshot .sqlite3.image-id sidecar'
$privateTls = Read-Host 'Existing private directory for new TLS subdirectories'
$params = @{
    Address = $ip
    Network = $network
    RunDirectory = $run
    CaDirectory = $ca
    ImageIdFile = $pin
    CertificateParent = $privateTls
}
& .\scripts\Recover-Finale.ps1 -Mode Preflight @params
```

Preflight is read-only. It verifies the selected address is assigned, the existing project volume and backend image match, the proxy image is cached, and the merged Compose profile keeps the backend private and publishes only the chosen IP on port 8443. It checks the current certificate and key against the original CA, checks Windows root trust and looks for conflicting listeners. If you already issued a matching certificate under that CA, set `$params.TlsDirectory = Read-Host 'Existing matching TLS directory'` and rerun preflight. Certificate preflight checks signature, key pairing, validity and IP SAN. The live HTTPS health check still uses Windows TLS validation.

## 3. Apply only with operator approval

```powershell
& .\scripts\Recover-Finale.ps1 -Mode Recover @params
```

The helper repeats preflight and asks you to type `RECOVER <selected IPv4>`. A blank or different reply aborts before certificate or deployment writes. If the selected origin is already healthy, the helper exits without requiring a change. When needed, it runs mkcert with the existing CA and writes a new certificate and key in a unique subdirectory of the private parent. Keep the CA key and server keys off the phone and out of the checkout.

Recovery uses the same Compose project with `up -d --no-build --pull never --wait`. Compose may replace containers to change a host binding. The helper creates no replacement database volume and does not touch the localhost project. It checks the backend image and volume again and calls `Invoke-RestMethod` on the new HTTPS health URL. Android must separately open the new HTTPS URL, confirm trust, sign in, and verify the original baseline before resuming the demo.

### Abort and rollback

- Missing project, volume, pinned image, override, CA, or private address means stop. Use localhost. Avoid ad hoc builds, registry pulls, or replacing the volume during the finale.
- If another process is listening on the selected address or wildcard port 8443, the helper aborts. Identify the listener outside the script. Keep localhost available.
- Before applying, record the prior address and retained TLS directory shown locally. If recovery fails, the script leaves the new files and existing volume in place for inspection. It does not perform automatic rollback.
- To return to a previous HTTPS binding after an approved change, reconnect to the trusted network that actually assigns the earlier IPv4. Set `$params.Address` to that address, `$params.Network` to the corresponding network, and `$params.TlsDirectory` to the previous certificate directory. Run **Preflight**, then **Recover** only after approval. This requires the existing project containers to be inspectable. If the old IP cannot be assigned, the container metadata is missing, or no certified route works, use localhost. The snapshot is available for a separate restore under Phase 6.2 if needed.

## 4. Emergency fallback and final checks

```powershell
& .\scripts\Recover-Finale.ps1 -Mode Fallback
```

Use `http://localhost:3306` on the laptop and sign in through two independent browser profiles. This check does not start a stopped fallback project. If speech becomes unavailable while either app is reachable, use the typed transcript and on-screen confirmation, or use manual completion. Before switching back to HTTPS, check task counts to avoid repeating work on a different snapshot.

- [ ] Check both health endpoints and open HTTPS from laptop and Android with no certificate warning.
- [ ] Confirm the manager still sees **1 total, 0 pending, 1 completed, 100%** and the Production member sees only the authorized itinerary.
- [ ] Test the venue network. If the phone cannot reach the laptop, use the trusted personal hotspot or localhost.
- [ ] On a rehearsal copy, run the physical fresh-task assignment and Android completion, including typed fallback.
- [ ] Treat physical iOS compatibility as unverified.

## 5. Operator acceptance

| Manual case | Result |
| --- | --- |
| 4A — Read-only diagnostics | Passed in the operator's Windows environment. Docker Engine 29.1.3 detected. Wi-Fi interface index 11 reported IPv4 `10.164.50.125` with prefix length 24. Primary HTTPS and localhost health returned OK, and the backend image ID matched the verified baseline exactly. |
| 4B — Existing hotspot preflight | Passed. The helper reported “The selected finale address is already healthy. No change needed.” The healthy-address shortcut avoided a deployment change. It did not exercise the complete network-change validation path. |
| 4C — Localhost fallback | Passed. The already running localhost endpoint returned OK. |

The operator has not yet verified a live network change using the new helper, campus Wi-Fi, physical fresh-task voice creation and completion, or physical iOS. The Phase 6.2 backup, restore and simultaneous-deployment results are separately recorded in [the Phase 6.2 acceptance record](PHASE6_2.md#6-acceptance-record).

Independent Phase 6.3 validation covered Windows PowerShell 5.1 syntax, Compose configuration resolution, and mocked recovery and abort paths in PowerShell 7. The Codex environment denied Docker Engine access and blocked Windows PowerShell 5.1 script execution. The operator's Windows results above confirm successful execution outside those restrictions.
