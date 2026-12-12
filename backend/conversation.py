"""Apply one intent to a conversation draft and its task records."""
from dataclasses import dataclass
from datetime import date, datetime
from hmac import compare_digest
import re
from uuid import uuid4

from fastapi import HTTPException

from .auth import EventAccess
from .coordination import IssueInput, create_issue, delete_task, task_alerts, update_status
from .deadline import NUMBER_WORDS, candidate_day, period_answer
from .event import IST
from .intent import INTELLIGENCE_QUERIES, Intent, classify
from .parser import clean, parse, spoken_deadline, task_key, team_mentions, words
from .replies import assignment_suggestion, localized_team, read_query, reply, unknown
from .store import Store

QUERIES = {*INTELLIGENCE_QUERIES, Intent.TASK_LIST, Intent.PENDING, Intent.COMPLETED, Intent.PROGRESS, Intent.ITINERARY, Intent.MY_PENDING, Intent.OVERDUE, Intent.BRIEFING}
MUTATIONS = {"created", "completed", "edited", "deleted", "started", "issue_reported"}
DETAIL_FIELDS = ("title", "team", "due_at")
FIELD_LABELS = {
    "title": r"^(?:rename(?:\s+(?:it|task))?\s+to|(?:(?:change|set)\s+)?(?:the\s+)?(?:task name|task title|title)(?:\s+(?:is|to|should be))?|(?:kaam|task) ka naam(?: hai)?|(?:काम|टास्क) का नाम(?: है)?|नाम बद(?:लो|ल दो))\s+",
    "team": r"^(?:(?:(?:change|set)\s+)?(?:the\s+)?(?:team|assignee)(?:\s+(?:is|to|should be))?|team(?:\s+ko)?\s+(?:change karo|badlo)|(?:टीम|ज़िम्मेदार टीम)(?:\s+(?:है|बदलो|बदल दो)))\s+",
    "due_at": r"^(?:(?:(?:change|set)\s+)?(?:the\s+)?(?:deadline|time|due time)(?:\s+(?:is|to|should be))?|(?:deadline|time)(?:\s+ko)?\s+(?:change karo|badlo)|(?:समय सीमा|समय)(?:\s+(?:है|बदलो|बदल दो)))\s+",
}


@dataclass(frozen=True)
class VoiceContext:
    language: str
    text: str
    replace: bool
    confirmation_id: str | None
    access: EventAccess
    teams: dict
    event_name: str = ""


def make_draft(operation, phase="collecting", **values):
    return {"operation": operation, "phase": phase, "ready": phase == "awaiting_confirmation", **values}


def confirmation(turn, draft, now):
    if draft["phase"] != "awaiting_confirmation":
        draft = {**draft, "phase": "awaiting_confirmation", "ready": True, "confirmation_id": uuid4().hex}
    title = draft["title"]
    operation = draft["operation"]
    event = turn.event_name
    if operation == "report_issue":
        description = draft["description"]
        priority = draft["priority"]
        team = localized_team(turn, draft["team"]) if draft.get("team") else ""
        extra = f" · {team}" if team else ""
        return reply(turn, "confirm", f'Report {priority} issue “{title}” in {event}{extra}? {description} Say yes to proceed.',
                     f'{event}{extra} में “{title}” समस्या ({priority}) दर्ज कर दूँ? {description} हाँ कहें।',
                     f'{event}{extra} mein “{title}” ({priority}) issue report kar doon? {description} Haan boliye.', draft)
    if operation == "start":
        return reply(turn, "confirm", f'Mark “{title}” in {event} as in progress? Say yes to proceed.',
                     f'{event} में “{title}” शुरू दर्ज कर दूँ? हाँ कहें।',
                     f'{event} mein “{title}” in progress mark kar doon? Haan boliye.', draft)
    if operation == "complete":
        return reply(turn, "confirm", f'Mark “{title}” as completed in {event}? Say yes to proceed.',
                     f'“{title}” को {event} में पूरा दर्ज कर दूँ? आगे बढ़ने के लिए हाँ कहें।',
                     f'“{title}” {event} mein complete mark kar doon? Aage badhne ke liye haan boliye.', draft)
    if operation == "delete":
        return reply(turn, "confirm", f'Delete task #{draft["task_id"]} “{title}” from {event}? Say yes to proceed.',
                     f'टास्क #{draft["task_id"]} “{title}” {event} से हटा दूँ? आगे बढ़ने के लिए हाँ कहें।',
                     f'Task #{draft["task_id"]} “{title}” {event} se delete kar doon? Aage badhne ke liye haan boliye.', draft)
    team = localized_team(turn, draft["team"])
    en, hi, roman = (spoken_deadline(draft["due_at"], now, lang) for lang in ("en", "hi", "hinglish"))
    if operation == "edit":
        return reply(turn, "confirm", f'Save changes to task #{draft["task_id"]} as “{title}”, {team}, due {en} IST in {event}? Say yes to proceed.',
                     f'टास्क #{draft["task_id"]} को “{title}”, {team} टीम, समय {hi} के साथ {event} में बदल दूँ? हाँ कहें।',
                     f'Task #{draft["task_id"]} ko “{title}”, {team} team aur {roman} ki deadline ke saath {event} mein update kar doon? Haan boliye.', draft)
    return reply(turn, "confirm", f'Assign “{title}” to {team}, due {en} IST in {event}? Say yes to proceed.',
                 f'“{title}” {event} में {team} टीम को सौंप दूँ? समय सीमा {hi}, भारतीय समय है। आगे बढ़ने के लिए हाँ कहें।',
                 f'“{title}” {event} mein {team} team ko assign kar doon? Deadline {roman}, Indian time hai. Aage badhne ke liye haan boliye.', draft)


def clarification(turn, draft, now):
    if draft["operation"] == "report_issue":
        return review_issue(turn, draft, "", now)
    if draft.get("date_error"):
        return reply(turn, "clarify", "I couldn’t use that calendar date. Say the deadline with a valid date and time, for example 12 December at 5 PM.",
                     "यह तारीख़ समझ नहीं आई। सही तारीख़ और समय बताइए, जैसे 12 दिसंबर शाम 5 बजे।",
                     "Yeh date samajh nahi aayi. Sahi date aur time bataiye, jaise 12 December shaam 5 baje.", draft)
    if draft.get("calendar_day") and not draft.get("due_at") and not draft.get("time_options"):
        day = date.fromisoformat(draft["calendar_day"]).strftime("%d %b %Y")
        return reply(turn, "clarify", f"What time on {day}? Include AM or PM.",
                     f"{day} को कितने बजे? सुबह या शाम भी बताइए।",
                     f"{day} ko kitne baje? Subah ya shaam bhi batayein.", draft)
    if options := draft.get("time_options"):
        en = [spoken_deadline(t, now, "en") for t in options]
        hi = [spoken_deadline(t, now, "hi") for t in options]
        roman = [spoken_deadline(t, now, "hinglish") for t in options]
        return reply(turn, "clarify", f"Did you mean {en[0]} or {en[1]} IST?",
                     f"आपका मतलब {hi[0]} है या {hi[1]}?", f"{roman[0]} ya {roman[1]}? Kaunsa time rakhein?", draft)

    if draft["phase"] == "awaiting_task":
        suffix = " " + ", ".join(f'#{row["id"]} {row["title"]}' for row in draft.get("choices", [])[:4])
        return reply(turn, "clarify", "Please say the exact task name or task number." + suffix,
                     "काम का पूरा नाम या नंबर बताइए।" + suffix,
                     "Task ka poora naam ya task number boliye." + suffix, draft)

    if draft.get("title") and draft.get("team") and not draft.get("due_at"):
        title = draft["title"]
        return reply(turn, "clarify", f'What is the deadline for “{title}”?',
                     f'“{title}” की समय सीमा कब है?', f'“{title}” ki deadline kab hai?', draft)

    fields = [
        ("title", "the task name (say ‘task name is…’)", "काम का नाम (कहें ‘काम का नाम है…’)", "task ka naam (boliye ‘kaam ka naam hai…’)"),
        ("team", "the responsible team", "ज़िम्मेदार टीम", "responsible team"),
        ("due_at", "the deadline", "समय सीमा", "deadline"),
    ]
    missing = [entry for entry in fields if not draft.get(entry[0])]
    if draft["operation"] == "edit" and not missing:
        task = draft["original"]
        current = localized_team(turn, task["team"])
        return reply(turn, "clarify",
                     f'Editing “{task["title"]}” ({current}). Say “rename to…”, “team is…” or “deadline is…”.',
                     f'“{task["title"]}” ({current}) बदल रहे हैं। कहें “काम का नाम है…”, “टीम है…” या “समय है…”।',
                     f'“{task["title"]}” ({current}) edit kar rahe hain. Boliye “rename to…”, “team is…” ya “deadline is…”.', draft)
    en, hi, roman = (", ".join(entry[index] for entry in missing) for index in (1, 2, 3))
    if draft.get("team_conflict"):
        return reply(turn, "clarify", f"I heard multiple teams. Please give {en}.",
                     f"एक से ज़्यादा टीमें सुनाई दीं। कृपया बताएं: {hi}।",
                     f"Ek se zyada teams sunai di. Please batayein: {roman}.", draft)
    return reply(turn, "clarify", f"Please tell me {en}.", f"कृपया बताइए: {hi}।", f"Please batayein: {roman}.", draft)


def task_id(text, allow_spoken_number=False):
    prefix = re.match(r"^(?:task(?: number)?|number|टास्क(?: नंबर)?|नंबर)\s+", text, re.I)
    value = text[prefix.end():] if prefix else text
    number = value.removeprefix("#")
    if re.fullmatch(r"[0-9]{1,12}", number):
        return int(number)
    if prefix or allow_spoken_number:
        return NUMBER_WORDS.get(words(number))
    return None


def targets(db, access, value, *, choices=(), exact_only=False, allow_spoken_number=False):
    rows = Store.read_tasks(db, access.event_id, team_id=None if access.manager else access.team_id,
                            include_version=True)
    if choices:
        allowed = {row["id"] for row in choices}
        rows = [row for row in rows if row["id"] in allowed]
    identifier = task_id(value, allow_spoken_number=allow_spoken_number)
    if identifier is not None:
        return [row for row in rows if row["id"] == identifier]
    key = task_key(value)
    candidates = [(row, task_key(row["title"])) for row in rows]
    exact = [row for row, name in candidates if name == key]
    if exact or exact_only or not key:
        return exact
    return [row for row, name in candidates if f" {key} " in f" {name} "]


def begin_task_action(db, turn, operation, value, now, previous=None):
    if not value:
        return clarification(turn, previous or make_draft(operation, "awaiting_task"), now)
    matches = targets(db, turn.access, value, choices=previous.get("choices", []) if previous else [],
                      exact_only=bool(previous), allow_spoken_number=bool(previous))
    if operation in {"complete", "start"}:
        open_rows = [row for row in matches if row["status"] != "completed"]
        if matches and not open_rows:
            return reply(turn, "info", "That task is already completed.", "वह काम पहले से पूरा है।",
                         "Woh task pehle se complete hai.")
        matches = [row for row in open_rows if turn.access.may_complete(row["team"], row["assignee_user_id"])]
        if open_rows and not matches:
            raise HTTPException(403, "You cannot update this task.")
        if operation == "start" and len(matches) == 1 and matches[0]["status"] == "in_progress":
            return reply(turn, "info", "That task is already in progress.", "वह काम पहले से शुरू है।",
                         "Woh task pehle se in progress hai.")
    if len(matches) != 1:
        if previous and not matches:
            return unknown(turn, previous)
        choices = [{"id": row["id"], "title": row["title"]} for row in matches]
        draft = make_draft(operation, "awaiting_task", choices=choices)
        candidates = " " + ", ".join(f'#{row["id"]} {row["title"]}' for row in choices[:4])
        if choices:
            return reply(turn, "clarify", "More than one task matches. Say the full title or task number." + candidates,
                         "एक से ज़्यादा काम मिले। पूरा नाम या नंबर बताइए।" + candidates,
                         "Ek se zyada tasks mile. Poora naam ya task number boliye." + candidates, draft)
        return reply(turn, "clarify", f'I couldn’t find “{value}”. Say the exact task name or task number.',
                     f'“{value}” नहीं मिला। काम का पूरा नाम या नंबर बताइए।',
                     f'“{value}” nahi mila. Task ka poora naam ya number boliye.', draft)
    task = matches[0]
    draft = make_draft(operation, task_id=task["id"], original=task, **{field: task[field] for field in DETAIL_FIELDS})
    return clarification(turn, draft, now) if operation == "edit" else confirmation(turn, draft, now)


def update_fields(draft, value, now, *, catalog, full=False, explicit_only=False):
    """Apply only an explicit command or a reply constrained by the current fields."""
    updated = {**draft, "phase": "collecting", "ready": False}
    options = draft.get("time_options", [])
    value = clean(value).strip(" ,.!?।")
    if not draft.get("date_error") and options and (chosen := period_answer(value, options, now)):
        updated["due_at"] = chosen
        updated.pop("time_options", None)
        return updated

    field = None
    if not full:
        for name, pattern in FIELD_LABELS.items():
            if match := re.match(pattern, value, re.I):
                field = name
                value = value[match.end():].strip(" ,.:")
                break
        if field == "title":
            if value and any(char.isalpha() for char in value):
                updated["title"] = value
                return updated
            return None

    if explicit_only and field is None:
        return None
    reference = candidate_day(options)
    if draft.get("calendar_day"):
        reference = date.fromisoformat(draft["calendar_day"])
    parsed = parse(value, now, reference_day=reference, catalog=catalog)
    if not full and parsed.title and field != "due_at":
        return None
    resolved = False
    if full and parsed.title:
        updated["title"] = parsed.title
        resolved = True
    if field != "due_at" and (parsed.team or parsed.team_conflict):
        if parsed.team_conflict:
            updated.pop("team", None)
            updated["team_conflict"] = True
        else:
            updated["team"] = parsed.team
            updated.pop("team_conflict", None)
        resolved = True
    if field != "team" and parsed.date_error:
        updated["date_error"] = True
        for key in ("due_at", "time_options", "calendar_day"):
            updated.pop(key, None)
        return updated
    if field != "team" and parsed.calendar_day:
        updated["calendar_day"] = parsed.calendar_day.isoformat()
        updated.pop("date_error", None)
        if not (parsed.due_at or parsed.time_options):
            if draft.get("due_at"):
                previous = datetime.fromisoformat(draft["due_at"]).astimezone(IST).time()
                updated["due_at"] = datetime.combine(parsed.calendar_day, previous, IST).isoformat()
            else:
                updated.pop("time_options", None)
            return updated
    if field != "team" and parsed.has_day and (parsed.due_at or parsed.time_options):
        updated.pop("date_error", None)
        updated["calendar_day"] = (parsed.due_at or parsed.time_options[0])[:10]
    if field != "team" and (parsed.due_at or parsed.time_options):
        if updated.get("date_error"):
            return updated
        if parsed.due_at:
            updated["due_at"] = parsed.due_at
            updated.pop("time_options", None)
        else:
            updated["time_options"] = parsed.time_options
            updated.pop("due_at", None)
        resolved = True
    if full or resolved:
        return updated
    return None


def review(turn, draft, now):
    if all(draft.get(field) for field in DETAIL_FIELDS):
        if draft["operation"] == "edit" and all(draft[field] == draft["original"][field] for field in DETAIL_FIELDS):
            return clarification(turn, draft, now)
        return confirmation(turn, draft, now)
    return clarification(turn, draft, now)


def duplicate(db, event_id, draft):
    rows = db.execute("""SELECT id, title, due_at FROM tasks
                         WHERE event_id = ? AND deleted_at IS NULL AND assigned_team_id = ? AND id != ?""",
                      (event_id, draft["team"], draft.get("task_id", 0)))
    due = datetime.fromisoformat(draft["due_at"]).astimezone(IST)
    return any(task_key(row["title"]) == task_key(draft["title"])
               and datetime.fromisoformat(row["due_at"]).astimezone(IST) == due for row in rows)


def apply_confirmation(db, turn, draft, now):
    turn.access.require_writable()
    title = draft["title"]
    operation = draft["operation"]
    moment = now.isoformat()
    identifier = draft.get("task_id")
    access = turn.access
    if operation == "report_issue":
        issue = IssueInput(title=title, description=draft["description"], priority=draft["priority"], team_id=draft.get("team"))
        issue_id = create_issue(db, access, issue, now)
        return reply(turn, "issue_reported", f'Issue #{issue_id} reported in {turn.event_name}.',
                     f'{turn.event_name} में समस्या #{issue_id} दर्ज हुई।',
                     f'{turn.event_name} mein issue #{issue_id} report ho gaya.')
    if operation not in {"complete", "start"} and not access.manager:
        raise HTTPException(403, "Only an event manager can change this task.")
    if operation != "create":
        row = db.execute("""
            SELECT * FROM tasks WHERE event_id = ? AND id = ? AND deleted_at IS NULL
        """, (access.event_id, identifier)).fetchone()
        if row is None or row["version"] != draft["original"].get("version"):
            return reply(turn, "info", "That task changed. Please review it before trying again.",
                         "वह काम बदल चुका है। दोबारा निर्देश देने से पहले उसे देख लें।",
                         "Woh task badal gaya hai. Phir se command dene se pehle task dekh lijiye.")
        if operation in {"complete", "start"} and not access.may_complete(row["assigned_team_id"], row["assignee_user_id"]):
            raise HTTPException(403, "You cannot update this task.")
    if operation in {"create", "edit"} and duplicate(db, access.event_id, draft):
        return reply(turn, "info", "That task already exists with the same team and deadline.",
                     "उसी टीम और समय सीमा के साथ यह काम पहले से मौजूद है।",
                     "Isi team aur deadline ke saath yeh task pehle se hai.")
    if operation == "create":
        cursor = db.execute("""
            INSERT INTO tasks (event_id, title, assigned_team_id, due_at, status, created_at)
            VALUES (?, ?, ?, ?, 'open', ?)
        """, (access.event_id, title, draft["team"], draft["due_at"], moment))
        Store.record_activity(db, access.event_id, cursor.lastrowid, "created", moment, actor_user_id=access.user_id)
        task_alerts(db, access.event_id, cursor.lastrowid, moment)
        team = localized_team(turn, draft["team"])
        return reply(turn, "created", f'Assigned “{title}” to {team}.',
                     f'“{title}” {team} टीम को सौंप दिया।', f'“{title}” {team} team ko assign kar diya.')
    # The version check and task/activity writes share the same BEGIN IMMEDIATE transaction.
    task_scope = (access.event_id, identifier)
    if operation == "edit":
        db.execute("""
            UPDATE tasks SET title = ?, due_at = ?, assigned_team_id = ?,
                assignee_user_id = CASE WHEN assigned_team_id = ? THEN assignee_user_id END,
                version = version + 1
            WHERE event_id = ? AND id = ?
        """, (title, draft["due_at"], draft["team"], draft["team"], *task_scope))
        Store.record_activity(db, access.event_id, identifier, "edited", moment, actor_user_id=access.user_id)
        if row["due_at"] != draft["due_at"]:
            Store.record_activity(db, access.event_id, identifier, "edited", moment, actor_user_id=access.user_id, detail="deadline_changed")
        if row["assigned_team_id"] != draft["team"]:
            Store.record_activity(db, access.event_id, identifier, "edited", moment, actor_user_id=access.user_id, detail="reassigned")
        task_alerts(db, access.event_id, identifier, moment, row)
        return reply(turn, "edited", f'Saved changes to “{title}”.',
                     f'“{title}” में बदलाव सहेज दिए।', f'“{title}” ke changes save ho gaye.')
    if operation == "delete":
        delete_task(db, access, row, now)
        return reply(turn, "deleted", f'Deleted “{title}”.', f'“{title}” हटा दिया।', f'“{title}” delete kar diya.')

    update_status(db, access, row, "completed" if operation == "complete" else "in_progress", now)
    if operation == "start":
        return reply(turn, "started", f'Marked “{title}” as in progress.',
                     f'“{title}” शुरू दर्ज हुआ।', f'“{title}” in progress mark ho gaya.')
    return reply(turn, "completed", f'Marked “{title}” as completed.',
                 f'“{title}” पूरा दर्ज हो गया।', f'“{title}” complete mark ho gaya.')


def review_issue(turn, draft, value, now):
    text = clean(value).strip(" .,!?:।")
    draft = {**draft, "phase": "collecting", "ready": False}
    if not draft.get("title"):
        text, separator, team_id = text.rpartition("; team: ") if "; team: " in text else (text, "", "")
        if separator:
            if team_id not in turn.teams:
                return reply(turn, "clarify", "Choose a team in this event or leave it blank.",
                             "इस इवेंट की टीम चुनें या टीम खाली छोड़ें।", "Is event ki team chuniye ya blank chhodiye.", draft)
            draft["team"] = team_id
        title, _, description = text.partition(";")
        subject = re.split(r"\s+(?:mein problem hai|में समस्या है)$", title.strip(), flags=re.I)[0]
        if subject:
            draft["title"] = subject[:80]
            if description.strip():
                draft["description"] = description.strip()[:500]
            teams = {item[0] for item in team_mentions(text, turn.teams.values())}
            if not separator and len(teams) == 1:
                draft["team"] = next(iter(teams))
    elif text:
        draft["description"] = re.sub(r"^(?:description|details|विवरण)\s*[: ,]+", "", text, flags=re.I).strip()[:500]
    if draft.get("title") and draft.get("description"):
        return confirmation(turn, draft, now)
    if not draft.get("title"):
        return reply(turn, "clarify", "What is the issue title?", "समस्या का शीर्षक बताइए।",
                     "Issue ka title bataiye.", draft)
    return reply(turn, "clarify", f'What happened with “{draft["title"]}”? Give a short description.',
                 f'“{draft["title"]}” में क्या हुआ? थोड़ा विवरण दें।',
                 f'“{draft["title"]}” mein kya hua? Thoda detail bataiye.', draft)


def process_turn(db, turn, now, draft, instruction):
    # Earlier builds could propose tasks from unrelated speech. Require a fresh proposal for those drafts.
    if draft and "phase" not in draft:
        draft = None
    intent = instruction.intent
    if intent in {Intent.CREATE, Intent.EDIT, Intent.DELETE, Intent.COMPLETE, Intent.START, Intent.ISSUE}:
        turn.access.require_writable()
    if intent in {Intent.CREATE, Intent.EDIT, Intent.DELETE} and not turn.access.manager:
        raise HTTPException(403, "Only an event manager can create, edit or delete tasks.")

    if intent in QUERIES:
        return read_query(db, turn, instruction, now, draft)
    if intent == Intent.CANCEL:
        return reply(turn, "cancelled", "Cancelled. What would you like to do next?",
                     "रद्द कर दिया। अब आप क्या करना चाहेंगे?", "Cancel kar diya. Ab kya karna hai?")
    if intent == Intent.CONFIRM:
        if draft and draft["phase"] == "awaiting_confirmation":
            if not compare_digest(turn.confirmation_id or "", draft["confirmation_id"]):
                return confirmation(turn, draft, now)
            return apply_confirmation(db, turn, draft, now)
        if draft:
            return clarification(turn, draft, now)
        return reply(turn, "info", "There is no instruction ready to confirm.",
                     "पुष्टि के लिए कोई निर्देश तैयार नहीं है।", "Confirm karne ke liye koi instruction taiyaar nahi hai.")

    if intent == Intent.CORRECT:
        if not draft and (not turn.access.manager or turn.access.status == "archived"):
            return reply(turn, "info", "There is no unfinished instruction to correct.",
                         "बदलने के लिए कोई अधूरा निर्देश नहीं है।", "Correct karne ke liye koi pending instruction nahi hai.")
        if not draft:
            return reply(turn, "info", "There is no unfinished instruction to correct. To change a saved task, say ‘edit task’ and its number.",
                         "बदलने के लिए कोई अधूरा निर्देश नहीं है। सहेजा हुआ काम बदलने के लिए ‘टास्क बदलो’ और उसका नंबर बोलें।",
                         "Correct karne ke liye koi pending instruction nahi hai. Saved task badalne ke liye uska number bolkar edit maangiye.")
        if draft["operation"] == "report_issue":
            return review_issue(turn, draft, instruction.value, now)
        if draft["operation"] not in {"create", "edit"}:
            return begin_task_action(db, turn, draft["operation"], instruction.value, now) if instruction.value else unknown(turn, draft)
        replacement = classify(instruction.value, turn.teams.values())
        if replacement.intent == Intent.CREATE:
            base = make_draft("create") if draft["operation"] == "create" else draft
            return review(turn, update_fields(base, replacement.value, now, catalog=turn.teams.values(), full=True), now)
        # A correction can begin with more than one cue, for example “actually, make it 6 PM”.
        candidates = [turn.text, instruction.value]
        if replacement.intent == Intent.CORRECT:
            candidates.append(replacement.value)
        for candidate in candidates:
            if updated := update_fields(draft, candidate, now, catalog=turn.teams.values()):
                return review(turn, updated, now)
        return unknown(turn, draft)

    if intent == Intent.CREATE:
        if draft and not turn.replace:
            return confirmation(turn, draft, now) if draft["ready"] else clarification(turn, draft, now)
        return review(turn, update_fields(make_draft("create"), instruction.value, now, catalog=turn.teams.values(), full=True), now)

    if intent == Intent.ISSUE:
        if draft and not turn.replace:
            if draft["operation"] == "report_issue" and not draft["ready"]:
                return review_issue(turn, draft, instruction.value, now)
            if draft["ready"]:
                return confirmation(turn, draft, now)
            return clarification(turn, draft, now)
        return review_issue(turn, make_draft("report_issue", priority=instruction.priority.lower()), instruction.value, now)

    if intent in {Intent.COMPLETE, Intent.START, Intent.EDIT, Intent.DELETE}:
        if draft and not turn.replace:
            if draft["phase"] == "awaiting_task" and draft["operation"] == intent.value:
                return begin_task_action(db, turn, intent.value, instruction.value, now, previous=draft)
            return confirmation(turn, draft, now) if draft["ready"] else clarification(turn, draft, now)
        return begin_task_action(db, turn, intent.value, instruction.value, now)

    if draft and draft["phase"] == "collecting" and draft["operation"] == "report_issue":
        return review_issue(turn, draft, turn.text, now)
    if intent == Intent.UNKNOWN and (suggestion := assignment_suggestion(turn, now)):
        # A plain “yes” to this guidance must not confirm a previous, unrelated proposal.
        return suggestion
    if draft and draft["ready"] and draft["operation"] in {"create", "edit"}:
        if updated := update_fields(draft, turn.text, now, catalog=turn.teams.values(), explicit_only=True):
            return review(turn, updated, now)
    if draft and draft["phase"] == "collecting":
        if updated := update_fields(draft, turn.text, now, catalog=turn.teams.values()):
            return review(turn, updated, now)
    if draft and draft["phase"] == "awaiting_task":
        return begin_task_action(db, turn, draft["operation"], clean(turn.text).rstrip(".!?। "), now, previous=draft)
    return unknown(turn, draft)
