# Phase 4.1 functional stabilization

Phase 4 was preserved on `round3-development` as `1bcadc3da266f15c0ce6763c76252d64250d039b` after 119 backend and 22 frontend tests passed. The Phase 4.1 changes are available in the working tree for review.

## Findings and fixes

| Finding | Fix |
| --- | --- |
| The task-card buttons constructed assistant commands. The member's Complete button proposed a voice action, which still needed a successful confirmation before any write. The existing completion API could complete eligible tasks. The exact audio and browser callbacks from the reported session were unavailable. | Edit opens a manual form for the name, deadline, team, individual assignee, priority and status. Start, Complete and Delete open on-screen confirmation dialogs. Manual controls call the task API directly. |
| Devanagari confirmations relied on an exact phrase list. The colloquial “हां कर दो” was missing even though “हाँ कर दो” was recognized. | Added the missing variant and common cancellation phrases. The parser normalizes punctuation for replies such as “Yes, confirm”. The backend still requires the pending proposal's exact token and verifies the event, account, login session, workspace, conversation and any applicable task version. |
| The deadline parser understood clocks and relative days. A month-and-day phrase survived in the title while the time used the default Kolkata day. | Calendar dates are extracted before clock matching and removed from the title. Invalid or conflicting dates lead to clarification. A time-only reply cannot silently supply an invalid date. Date-only replies keep their date while the assistant asks for a time. |
| A cached response to the original proposal could replay its old draft after completion or cancellation. The assistant also accepted drafts from readouts. | Proposal replays check current conversation state and task version. Completion and cancellation clear the controls, readouts leave local proposal state alone, and newer task snapshots can invalidate stale controls. The request lock and receipt retry ID prevent duplicate writes. |
| Hinglish used a single Hindi recognition locale. An already-started browser recording had no application listening limit. Empty captures could erase editable text. | Added an English-recognition Hinglish option using `en-IN` with the same multilingual parser. Recording has an 18-second listening limit and bounded stop recovery. Empty captures preserve editable text. Switching locale discards callbacks from the old recognizer and retains the current proposal and transcript. |

Manual and voice completion now run through the same status write. The status, IST completion timestamp, actor activity and recipient notifications are recorded in the same transaction. The existing scoped conditional synchronization refreshes the manager's progress. A stale version still requires the user to review before submitting again.

Phase 4.1 uses schema version 4. No new migration is needed for the isolated Phase 4 review volume.

## Rebuild and verify using the existing volume

Run in Windows PowerShell. Keep the same Compose project name so it reuses `eventsaathi-round3-review_eventsaathi-data`.

```powershell
Set-Location -LiteralPath 'C:\Users\ANKUSH\OneDrive\Documents\Desktop\EventSaathi'
$env:EVENTSAATHI_PORT = '3001'
docker volume inspect eventsaathi-round3-review_eventsaathi-data --format '{{.Name}}'
docker compose -p eventsaathi-round3-review config --quiet
docker compose -p eventsaathi-round3-review up --build -d --wait --wait-timeout 120
docker compose -p eventsaathi-round3-review ps
Invoke-RestMethod -Uri 'http://localhost:3001/api/health'
```

Open [localhost:3001](http://localhost:3001). The health endpoint should return `status: ok`. The commands reuse the existing database volume and accounts. If health fails, run `docker compose -p eventsaathi-round3-review logs --tail 100 eventsaathi`. No `.env` file or API key is required.

## Manual verification

1. Open the event as manager and as member in independent Chrome sessions. As manager, choose **Edit** and change all six fields. Set the assignee to the member. Save and check **My Tasks** in the member session. The assistant should stay idle during manual controls.
2. As the member, choose **Start**, cancel the confirmation once, then start and confirm. Choose **Complete** and confirm. The manager should see the new status, progress and activity on the next visible poll, with a completion notification. Try updating a task assigned to another individual and verify that the member has no eligible action.
3. As manager, open Edit on one copy of a task and change the task from another manager tab. Saving the old editor should prompt review of the latest version. Test Delete first with Cancel, then confirm on a disposable task.
4. Say or type “Stage setup 12 December shaam 5 baje tak production team ko assign karo”. Check the title and displayed deadline before confirming. Try “31 November at 5 PM” and check that the assistant asks for a valid date. Try “Task name is …” and “Change the deadline to …” before confirming.
5. For voice completion, prepare an eligible task, ask to complete it, and reply “Haan kar do”, “हां कर दो” or “Yes, confirm”. Use a new task for each positive confirmation. Try “Rehne do” to cancel a separate proposal. Refresh or wait for background sync and verify that the previous Confirm and Cancel controls stay cleared.
6. Retest real microphones in both Hinglish recognition modes and in Hindi and English. Pause without speaking, switch language during capture and resume, and test English event terms in a mixed command. The transcript remains editable and the typed fallback exercises the same parser.

## Manual baseline reported by the reviewer

The isolated Compose project built and started, and its health checks passed. The reviewer used independent manager and member Chrome sessions and verified:

- Manager and member sign-in, multi-event management, manual task editing and completion.
- English and Hindi typed task creation, English and Hinglish live voice task creation, and explicit and relative deadlines.
- Member voice completion, the confirmation phrase “हां कर दो”, confirmation controls clearing after execution, and manager synchronization after member completion.

The reviewer also captured three inputs this final patch addresses. The natural Hindi assignment “प्रोडक्शन टीम को फूल की सजावट का काम दे दो” should now clarify the deadline. “I'll find” and “शॉप दो” are possible recognition substitutions for “Assign” and “सौंप दो”. They can produce review-only guidance and never become assignment intents by themselves.

## Final acceptance reported by the reviewer

The final Docker review instance started and passed health checks. The manager and team-member Chrome sessions verified authentication, event management, manual editing and completion, cross-session synchronization, assignment in English, Hindi and Hinglish, and Hindi deadline clarification. They also verified contextual speech correction, premature confirmation rejection, explicit confirmation of corrected commands, clearing of confirmation controls, duplicate task detection and no-speech recovery.

Browser-dependent recognition accuracy remains a limitation. The final acceptance report did not separately identify physical Android or iPhone checks, microphone permission denial and language switching.

## Final stabilization patch

- Natural Hindi assignments recognize “काम दे दो”, “काम देना है”, “काम सौंप दो”, “काम सौंपना है”, “जिम्मेदारी दे दो”, “असाइन करो”, and “असाइन कर दो”. The assistant removes the assignment wording from the title and asks for the deadline if it is missing.
- When an assignment is plausible but the action is unclear, localized guidance offers a suggestion in English, Hindi or Hinglish. Selecting it only fills the editable transcript. Submitting it creates a fresh proposal only when the task, event, team and deadline can be read back. Confirmation still requires the exact token. An uncertain turn clears any previous proposal so a reply of “yes” cannot apply it.
- The native recognizer requests up to three alternatives when the browser supports that option. Alternative transcripts are offered for review. Experimental phrase biasing was left out because support depends on the recognition engine and an unsupported model can reject the hints. [Web Speech alternatives](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/maxAlternatives), [phrase biasing](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/phrases), [recognition errors](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognitionErrorEvent/error)
- Failed or empty captures retain the editable transcript. A permission-denial or timeout recovery drains the old recognizer before the next activation. Manual task forms are independent of microphone state.

## Final acceptance checklist

- [ ] Rebuild the existing project using the PowerShell commands above and confirm the health endpoint on port 3001.
- [ ] Say or type “प्रोडक्शन टीम को फूल की सजावट का काम दे दो”. Supply the deadline and verify the readback includes the title, event, team and deadline. Confirm once.
- [ ] Type “I'll find flower decoration to the production team by 5 PM tomorrow” and “प्रोडक्शन टीम को फूल की सजावट का काम कल शाम 5 बजे तक शॉप दो”. Check that each offers a review-only suggestion. Click it, edit or submit it, then confirm the fresh proposal. A plain “yes” before resubmission should create zero tasks.
- [ ] Deny microphone permission, pause until no speech or timeout, switch recognition language mid-capture and activate the microphone again. Verify the prior transcript remains editable and that manual Edit, Start and Complete still work.
- [ ] Complete an eligible task from the member session and verify that the manager sees the update. Check that confirmation controls stay cleared.

## Remaining limits

Chrome chooses the recognized words. The alternative locale can help with English terms but can transcribe Hindi differently. Review the transcript and deadline readback before confirming. Supported calendar forms include day-month, English month-day, ISO and Indian day-first numeric dates. Without a year, a valid calendar date uses its next occurrence in Kolkata. Unusual spoken forms may need a clearer restatement. Browser speech acoustics and whether the two recognition locales improve a given speaker's transcript require live testing.

## Verification results

| Check | Result |
| --- | --- |
| Final patch backend | 165 passed. The existing Starlette/AnyIO deprecation warning remains. |
| Final patch frontend | 28 passed. Simulated browser events cover alternatives, permission denial, timeout, no speech, language switching and repeated activation. |
| Production frontend build | Passed. |
| Direct localhost HTTP | The final patch served the production bundle from a temporary SQLite instance. The exact Hindi assignment requested a deadline, “शॉप दो” offered a review-only correction, the older token was rejected, and explicit confirmation created one task. The previous Phase 4.1 smoke also covered independent manager and member sessions, manual completion and conditional synchronization. |
| Docker Compose | Configuration passed for loopback port 3001 and the existing review volume. Container rebuild and startup could not be verified from Codex. Docker reported `permission denied while trying to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`. |
| Manual browser and microphone | The reviewer also verified the final patch in Chrome as documented above. |

## Files changed

| Area | Files |
| --- | --- |
| Task API and activity | `backend/coordination.py`, `backend/event_routes.py` |
| Deadline and voice conversation | `backend/calendar_date.py`, `backend/deadline.py`, `backend/parser.py`, `backend/conversation.py`, `backend/voice_routes.py` |
| Manual workflow and assistant | `src/Coordination.jsx`, `src/Dashboard.jsx`, `src/main.jsx`, `src/style.css`, `src/Assistant.jsx`, `src/proposals.js`, `src/speech.js` |
| Tests and documentation | `tests/test_stabilization.py`, `tests/proposals.test.js`, `tests/speech.test.js`, `package.json`, `README.md`, `docs/PHASE4_1.md` |

The final patch updates \`backend/conversation.py\`, \`backend/intent.py\`, \`backend/parser.py\`, \`backend/replies.py\`, \`src/Assistant.jsx\`, \`src/speech.js\`, \`src/style.css\`, \`tests/test_stabilization.py\`, \`tests/speech.test.js\`, and this guide.
