# EventSaathi

**Speak. Assign. Execute.**

A voice-first event operations desk for **Wispr × Scaler – India Runs on Voice**. EventSaathi helps event planners, vendors, and freelancers coordinate on-ground work for the livelihoods and small business theme.

## Run with Docker

Start Docker Desktop in Linux container mode. In the EventSaathi folder, run:

```sh
docker compose up
```

Open **http://localhost:3000**. The first run downloads the public base images and dependencies. Use `docker compose up --build` after changing the code. No API keys or environment file are required.

The frontend and API share one origin. A named volume holds the SQLite data across container restarts and `docker compose down`. See `.env.example` for the optional port override.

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

Use a browser with Web Speech recognition support, such as Chrome on localhost. Recognition can depend on the browser’s hosted speech service. FastAPI parses transcripts locally and speech synthesis uses the browser’s available voices. English recognition uses English (India), or en-IN. Hinglish recognition uses Hindi (India) and accepts transcripts containing Hindi, English, or both.

If recognition or microphone permission is unavailable, type in **Transcript** and use the send button. **Try an example** fills the field. The conversation shows assistant replies and lets you replay the latest one.

## Run directly on Windows

This serves the same production frontend and API on port 3000. Stop any other instance on that port first.

```powershell
npm.cmd ci
npm.cmd run build
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 3000
```

The direct run stores data in `data/eventsaathi.sqlite3`. On macOS or Linux, use `npm` and `.venv/bin/python`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd test
docker compose config --quiet
```

Backend tests use temporary SQLite databases and cover multilingual creation and completion, AM/PM clarification, Kolkata date boundaries, concurrent confirmations, cancellation, retries, and persistence. Additional cases cover intent routing, localized database queries, unrelated speech, revised proposals, and confirmed edit/delete. Frontend unit tests simulate speech events, including duplicate results and no-speech errors, and check Kolkata date and time formatting.

## Application structure

- `src/` contains the React and Tailwind dashboard and Web Speech implementation.
- `backend/` contains the FastAPI service, local parser, and SQLite store.
- The demo event, teams, people, tasks, and itinerary are fictional.
- The API exposes `GET /api/health`, `GET /api/dashboard`, and `POST /api/conversation`.
