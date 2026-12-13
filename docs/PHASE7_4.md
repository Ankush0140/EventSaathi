# Phase 7.4 acceptance report

**GO for the private two-browser localhost jury demonstration. NO-GO for public deployment.**

Acceptance covers the Phase 7 localhost build on port 3307 using independent manager and Production Executive browser sessions. The operator reported that both the rehearsal on port 3307 and the stable fallback on port 3306 returned health status `ok`.

- Phase 7 branch and accepted checkpoint are `phase7-event-intelligence` at `6c0ac6352cb6ac2c1e4b014e49296c2f6fb7bb2f`.
- The final audit verified a clean checkout and protected checkpoints `round3-development` at `ce369408463a5816951b55fb53847b9aea50b959` and `main` at `f185afabda5c1161e80949b6df9a4f9050bc944b`.

## Automated verification

| Check | Result |
| --- | --- |
| Backend, operator-reported unrestricted Windows PowerShell | **265 passed**, including all eight migration tests previously blocked by the sandbox hard-link operation. One existing Starlette/AnyIO `BlockingPortal` deprecation warning. |
| Frontend, operator-reported | **37 passed**, zero failures. |
| Total automated tests | **302 passed**, zero failures. Both suites ran immediately before the accepted application commit. |
| Earlier build and headless verification | Production Vite build passed. **96 responsive checks** passed, counted separately. |

## Operator-reported manual acceptance

| Check | Result |
| --- | --- |
| Multilingual readiness | **PASS.** English, Hindi and Hinglish queries produced correct transcripts and readiness replies. |
| Access isolation | **PASS.** Unauthorized Hospitality and cross-event queries disclosed no restricted data. |
| Pending proposal preservation | **PASS.** Hindi risk queries and unsupported scope queries preserved the completion proposal. |
| Voice completion and synchronization | **PASS.** The Production Executive completed **Power cable check (#9)** using the microphone and Hindi voice confirmation. The manager and member browsers synchronized. |
| Manager critical readiness | **PASS.** Progress moved from **50% to 75%** and remained **Needs attention** because **Missing guest badges** was still open. |
| Production critical readiness | **PASS.** Progress moved from **67% to 100%** and the team reached **Ready**. |
| Repeated confirmation and visible activity | **PASS.** Repeating confirmation returned no pending instruction. Recent activity displayed one completion entry at **11:56 AM**. |
| Database-level duplicate confirmation check | **PASS.** A read-only SQLite query on the Phase 7 localhost deployment counted `activity` rows for `task_id = 9` and `action = 'completed'`. Output was `task_9_completion_count=1` and the PowerShell exit-code check passed. |

## Limitations

- Speech recognition produced intermittent errors. Correcting the transcript before submitting recovered the command. The editable transcript and manual controls are available during the jury demonstration.
- Physical mobile and Phase 7 HTTPS acceptance are **untested**. The Round 3 physical-device results remain in the historical verification record.

## Outstanding security advisories

- Starlette advisories remain outstanding for file-response availability, Host header handling and Windows-specific static-file handling. The localhost demonstration uses Linux containers on Docker Desktop. [File responses](https://github.com/Kludex/starlette/security/advisories/GHSA-7f5h-v6xp-fcq8) · [Host handling](https://github.com/Kludex/starlette/security/advisories/GHSA-86qp-5c8j-p5mr) · [Windows StaticFiles](https://github.com/Kludex/starlette/security/advisories/GHSA-wqp7-x3pw-xc5r)
- The Vite development-server advisory remains outstanding. The rehearsal container serves the compiled production frontend through FastAPI. [Vite development server](https://github.com/vitejs/vite/security/advisories/GHSA-p4f5-76q4-ffq7)

Public deployment requires dependency remediation and regression testing before reconsideration.
