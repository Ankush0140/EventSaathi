"""Localized conversation and database-backed readouts."""
from datetime import datetime
import re

from .coordination import is_overdue
from .event import IST
from .intent import INTELLIGENCE_QUERIES, NON_INSTRUCTION, TEAM_CUE, Intent
from .parser import clean, parse, spoken_deadline, team_mentions, words
from .readiness import readiness_details
from .store import Store


def choose(turn, english, hindi, hinglish):
    return {"en": english, "hi": hindi, "hinglish": hinglish}[turn.language]


def reply(turn, kind, english, hindi, hinglish, draft=None, **extra):
    return {"kind": kind, "message": choose(turn, english, hindi, hinglish), "draft": draft, **extra}


def localized_team(turn, team_id):
    entry = turn.teams[team_id]
    return choose(turn, entry["name"], entry["hindi"] or entry["name"], entry["name"])


def unknown(turn, draft):
    if turn.access.status == "archived":
        return reply(turn, "unknown", "Ask for pending or completed tasks, event progress, or today’s schedule.",
                     "बाकी या पूरे काम, इवेंट की प्रगति या आज का कार्यक्रम पूछें।",
                     "Pending ya completed tasks, event progress ya aaj ka schedule poochhiye.", draft)
    if not turn.access.manager:
        return reply(turn, "unknown",
                     "Ask for pending or completed tasks, event progress or today’s schedule. You can start or complete a task assigned to you or your team.",
                     "बाकी या पूरे काम, इवेंट की प्रगति या आज का कार्यक्रम पूछें। आप अपने या अपनी टीम के काम को शुरू या पूरा कर सकते हैं।",
                     "Pending ya completed tasks, event progress ya aaj ka schedule poochhiye. Apne ya apni team ke task ko start ya complete kar sakte hain.",
                     draft)
    return reply(
        turn, "unknown",
        "I didn’t catch a supported command. Ask for pending or completed tasks, event progress, or today’s schedule. You can also assign, complete, edit, or delete a task. Please try again.",
        "यह निर्देश समझ नहीं आया। आप बाकी या पूरे काम, इवेंट की प्रगति या आज का कार्यक्रम पूछ सकते हैं। काम सौंपने, पूरा करने, बदलने या हटाने का निर्देश भी दे सकते हैं। फिर से बोलिए।",
        "Yeh command samajh nahi aayi. Pending ya completed tasks, event progress ya aaj ka schedule poochhiye. Task assign, complete, edit ya delete bhi kar sakte hain. Phir se boliye.",
        draft,
    )


MISHEARD_ASSIGN = (
    re.compile(r"^(?:i['’]?ll|i will)\s+find(?=\s|$)", re.I),
    re.compile(r"(?:^|\s)शॉप\s+दो$", re.I),
)


def assignment_suggestion(turn, now):
    if not turn.access.manager or turn.access.status == "archived":
        return None
    raw = clean(turn.text).strip(" .,!?।")
    normalized = words(raw)
    if not normalized or NON_INSTRUCTION.search(normalized):
        return None
    mismatch = next((pattern for pattern in MISHEARD_ASSIGN if pattern.search(raw)), None)
    candidate = mismatch.sub("", raw).strip(" ,:") if mismatch else raw
    parsed = parse(candidate, now, catalog=turn.teams.values())
    has_team_cue = re.search(TEAM_CUE, normalized) or any(
        explicit for _, _, _, explicit in team_mentions(candidate, turn.teams.values())
    )
    if not mismatch and not (has_team_cue and parsed.team and parsed.title and parsed.due_at):
        return None

    if parsed.title and parsed.team and parsed.due_at:
        title = re.sub(r"\s+(?:का|की|के)\s+काम$", "", parsed.title)
        team = localized_team(turn, parsed.team)
        date = datetime.fromisoformat(parsed.due_at).astimezone(IST)
        clock = f"{date:%Y-%m-%d} at {date.hour % 12 or 12}:{date.minute:02d} {'AM' if date.hour < 12 else 'PM'}"
        suggestion = choose(turn, f"Assign {title} to {team} by {clock}",
                            f"{team} को {title} का काम {clock} तक सौंप दो",
                            f"{title} {team} ko {clock} tak assign karo")
    elif parsed.title or parsed.team:
        # Keep spoken date text so an incomplete or invalid deadline still needs clarification.
        suggestion = choose(turn, f"Assign {candidate}", f"{candidate} असाइन करो", f"Assign {candidate}")
    else:
        suggestion = choose(turn, "Assign a task", "काम बनाओ", "Naya task banao")
    if len(suggestion) > 500:
        return None
    return reply(
        turn, "suggestion",
        "Did you mean to assign a task? Open the suggested wording in the transcript, check the details, and send it when ready.",
        "क्या आप कोई काम सौंपना चाहते थे? सुझाव को ट्रांसक्रिप्ट में खोलें, विवरण जाँचें और फिर भेजें।",
        "Kya aap task assign karna chahte the? Suggestion transcript mein kholiye, details check kijiye aur phir bhejiye.",
        suggestions=[suggestion],
    )


def listed(draft, headline, rows, labels, speech_labels):
    if not rows:
        return {"kind": "result", "message": headline, "spoken": headline, "draft": draft, "items": []}
    spoken = headline + " " + ". ".join(label[:90] for label in speech_labels[:3]) + "."
    return {"kind": "result", "message": "\n".join([headline, *labels]), "spoken": spoken, "draft": draft, "items": rows}


READINESS_STATUS = {
    "needs_attention": ("Needs attention: overdue critical tasks or open urgent issues need review.",
                        "ध्यान चाहिए: समय सीमा पार वाले ज़रूरी काम या खुली गंभीर समस्याएँ हैं।",
                        "Dhyan chahiye: overdue critical tasks ya open urgent issues review kijiye."),
    "not_assessed": ("Not assessed: no tasks are designated critical.",
                     "आकलन नहीं हुआ: कोई काम ज़रूरी के रूप में तय नहीं है।",
                     "Assessment nahi hua: koi task critical designate nahi hai."),
    "in_progress": ("In progress: some critical tasks are pending.",
                    "काम जारी है: कुछ ज़रूरी काम बाकी हैं।",
                    "Kaam jaari hai: kuch critical tasks pending hain."),
    "ready": ("Ready: all designated critical tasks are complete and no urgent issues are open.",
              "तैयारी पूरी: सभी तय ज़रूरी काम पूरे हैं और कोई गंभीर समस्या खुली नहीं है।",
              "Ready: sab designated critical tasks complete hain aur koi urgent issue open nahi hai."),
}


def read_intelligence(db, turn, instruction, now, draft):
    if instruction.value == "unsupported_scope":
        message = choose(turn,
                         "Ask about the selected event in your own scope. Switch events in My Events first.",
                         "अपने दायरे में चुने हुए इवेंट के बारे में पूछें। इवेंट बदलने के लिए My Events खोलें।",
                         "Apne scope mein selected event ke baare mein poochhiye. Event badalne ke liye My Events kholiye.")
        return listed(draft, message, [], [], [])
    access = turn.access
    team_id = None if access.manager else access.team_id
    tasks = Store.read_tasks(db, access.event_id, team_id=team_id, include_version=True)
    issues = Store.read_issues(db, access.event_id, access.user_id, team_id)
    details = readiness_details(tasks, issues, team_id=team_id, now=now)
    summary = details.summary
    scope = choose(turn, "Event scope", "इवेंट का दायरा", "Event ka scope") if team_id is None else choose(
        turn, "Team scope", "टीम का दायरा", "Team ka scope")
    total, completed = summary["critical_total"], summary["critical_completed"]
    pending, overdue, urgent = summary["critical_pending"], summary["critical_overdue"], summary["urgent_open_issues"]
    if instruction.intent == Intent.READINESS:
        headline = scope + ". " + choose(turn, *READINESS_STATUS[summary["status"]])
        if not total and urgent:
            headline = scope + ". " + choose(
                turn, "Needs attention: open urgent issues. No tasks are designated critical.",
                "ध्यान चाहिए: गंभीर समस्याएँ खुली हैं। कोई काम ज़रूरी के रूप में तय नहीं है।",
                "Dhyan chahiye: urgent issues open hain. Koi task critical designate nahi hai.")
        metrics = choose(
            turn, f"{completed} of {total} critical tasks complete. {pending} pending, {overdue} overdue. {urgent} urgent issues open.",
            f"{total} में से {completed} ज़रूरी काम पूरे हैं। {pending} बाकी हैं, {overdue} की समय सीमा बीत गई है। {urgent} गंभीर समस्याएँ खुली हैं।",
            f"{total} critical tasks mein se {completed} complete. {pending} pending, {overdue} overdue. {urgent} urgent issues open hain.",
        )
        percent = summary["critical_progress_percent"]
        if percent is not None:
            metrics += choose(turn, f" Critical completion: {percent}%.", f" ज़रूरी काम {percent} प्रतिशत पूरे हैं।",
                              f" Critical completion {percent} percent hai.")
        caveat = choose(turn, "Based on designated critical work and urgent issues.",
                        "यह तय ज़रूरी कामों और गंभीर समस्याओं पर आधारित है।",
                        "Yeh designated critical work aur urgent issues par based hai.")
        return {"kind": "result", "message": "\n".join((headline, metrics, caveat)), "spoken": headline + " " + metrics,
                "draft": draft, "scope": summary["scope"], "readiness": summary, "items": []}

    if instruction.intent == Intent.CRITICAL_PENDING:
        headline = choose(turn, f"Pending critical tasks: {pending}, overdue: {overdue}." if pending else "No pending critical tasks.",
                          f"{pending} ज़रूरी काम बाकी हैं, {overdue} की समय सीमा बीत गई है।" if pending else "कोई ज़रूरी काम बाकी नहीं है।",
                          f"{pending} critical tasks pending hain, {overdue} overdue." if pending else "Koi critical task pending nahi hai.")
        task_rows = details.pending
    else:
        headline = choose(turn, f"Operational risks: {overdue} overdue critical tasks, {urgent} open urgent issues."
                          if overdue or urgent else "No overdue critical tasks or open urgent issues identified.",
                          f"जोखिम: {overdue} ज़रूरी कामों की समय सीमा बीत गई है, {urgent} गंभीर समस्याएँ खुली हैं।"
                          if overdue or urgent else "कोई ज़रूरी काम समय सीमा के बाद बाकी नहीं है और कोई गंभीर समस्या खुली नहीं है।",
                          f"Operational risks: {overdue} overdue critical tasks, {urgent} open urgent issues."
                          if overdue or urgent else "Koi overdue critical task ya open urgent issue nahi mila.")
        task_rows = details.overdue

    overdue_ids = {task["id"] for task in details.overdue}
    items, labels, spoken = [], [], []
    for task in sorted(task_rows, key=lambda row: (datetime.fromisoformat(row["due_at"]), row["id"])):
        item = {key: task[key] for key in ("id", "title", "team", "due_at", "status")}
        item.update(kind="task", overdue=task["id"] in overdue_ids)
        items.append(item)
        status = (choose(turn, "In progress", "काम जारी", "Kaam jaari") if task["status"] == "in_progress"
                  else choose(turn, "Pending", "बाकी", "Pending"))
        if item["overdue"]:
            status += choose(turn, " · Overdue", " · समय सीमा पार", " · Overdue")
        title = " ".join(task["title"].split())
        deadline = spoken_deadline(task["due_at"], now, turn.language)
        labels.append(f'#{task["id"]} · {title} · {localized_team(turn, task["team"])} · {deadline} IST · {status}')
        spoken.append(title)
    if instruction.intent == Intent.OPERATIONAL_RISKS:
        for issue in details.urgent_issues:
            items.append({"kind": "issue", "id": issue["id"], "title": issue["title"],
                          "team": issue["team_id"], "status": issue["status"]})
            title = " ".join(issue["title"].split())
            label = choose(turn, "Open urgent issue", "खुली गंभीर समस्या", "Open urgent issue")
            labels.append(f'{label} #{issue["id"]} · {title}')
            spoken.append(title)
    return {**listed(draft, scope + ". " + headline, items, labels, spoken), "scope": summary["scope"]}


def read_query(db, turn, instruction, now, draft):
    intent = instruction.intent
    if intent in INTELLIGENCE_QUERIES:
        return read_intelligence(db, turn, instruction, now, draft)
    if intent in {Intent.ITINERARY, Intent.BRIEFING}:
        _, itinerary = Store.read_itinerary(db, turn.access.event_id,
                                            team_id=None if turn.access.manager else turn.access.team_id)
        rows = [row for row in itinerary
                if datetime.fromisoformat(row["starts_at"]).astimezone(IST).date() == now.astimezone(IST).date()]
        headline = choose(
            turn,
            f"Today’s itinerary has {len(rows)} items." if rows else "There are no itinerary items scheduled for today.",
            f"आज के कार्यक्रम में {len(rows)} सत्र हैं।" if rows else "आज के लिए कोई कार्यक्रम तय नहीं है।",
            f"Aaj ke schedule mein {len(rows)} items hain." if rows else "Aaj ke liye koi schedule nahi hai.",
        )
        if intent == Intent.BRIEFING:
            tasks = Store.read_tasks(db, turn.access.event_id, team_id=None if turn.access.manager else turn.access.team_id)
            waiting = sum(task["status"] != "completed" for task in tasks)
            late = sum(is_overdue(task, now) for task in tasks)
            headline += choose(turn, f" {waiting} unfinished tasks, {late} overdue.",
                               f" {waiting} काम बाकी हैं, {late} की समय सीमा बीत गई है।",
                               f" {waiting} tasks baaki hain, {late} overdue hain.")
        times = [spoken_deadline(row["starts_at"], now, turn.language) for row in rows]
        labels = [f'{time} · {row["title"]}' for time, row in zip(times, rows)]
        return listed(draft, headline, rows, labels, labels)

    team_id = None if turn.access.manager else turn.access.team_id
    requested = instruction.team_ids
    if requested is not None:
        if turn.access.manager and len(requested) > 1:
            return listed(draft, choose(turn, "Ask for one team at a time.", "एक बार में एक टीम के काम पूछिए।",
                                        "Ek baar mein ek team ke tasks poochhiye."), [], [], [])
        if len(requested) != 1 or (not turn.access.manager and requested[0] != team_id):
            return listed(draft, choose(turn, "No accessible tasks for that team in this event.",
                                        "इस इवेंट में उस टीम के कोई काम आपकी पहुँच में नहीं हैं।",
                                        "Is event mein us team ke koi tasks aapki pahunch mein nahi hain."), [], [], [])
        team_id = requested[0]
    tasks = Store.read_tasks(db, turn.access.event_id, team_id=team_id, include_version=True)
    if intent == Intent.PROGRESS:
        total = len(tasks)
        completed = sum(task["status"] == "completed" for task in tasks)
        pending = total - completed
        percent = (completed * 100 + total // 2) // total if total else 0
        return reply(
            turn, "result",
            f"Event progress is {percent}%. {completed} of {total} tasks completed, {pending} pending.",
            f"इवेंट की प्रगति {percent} प्रतिशत है। {total} में से {completed} काम पूरे हैं और {pending} बाकी हैं।",
            f"Event progress {percent} percent hai. {total} mein se {completed} tasks complete hain aur {pending} pending hain.",
            draft, progress={"total": total, "completed": completed, "pending": pending, "percent": percent},
        )

    is_completed = intent == Intent.COMPLETED
    personal = instruction.personal or intent == Intent.MY_PENDING
    if personal:
        tasks = [task for task in tasks if task["assignee_user_id"] == turn.access.user_id or (
            not turn.access.manager and task["assignee_user_id"] is None)]
    if intent == Intent.OVERDUE:
        tasks = [task for task in tasks if is_overdue(task, now)]
    date_field = "completed_at" if is_completed else "due_at"
    rows = [task for task in tasks if (intent == Intent.TASK_LIST or (task["status"] == "completed") == is_completed) and (
        not instruction.today or (
            task[date_field] and datetime.fromisoformat(task[date_field]).astimezone(IST).date() == now.date()
        )
    )]
    for item in rows:
        item.pop("version")
        item.pop("assignee_user_id")
    en = "completed" if is_completed else "overdue" if intent == Intent.OVERDUE else "pending"
    hi = "पूरे" if is_completed else "समय सीमा पार वाले" if intent == Intent.OVERDUE else "बाकी"
    when_hi = "आज के " if instruction.today else ""
    when_roman = "Aaj ke " if instruction.today else ""
    count = len(rows)
    headline = choose(
        turn,
        f"{count} {en} {'task' if count == 1 else 'tasks'}{' today' if instruction.today else ''}.",
        f"{when_hi}{hi} कामों की संख्या {count} है।",
        f"{when_roman}{en} tasks: {count}.",
    )
    if intent == Intent.TASK_LIST or requested is not None or personal:
        scope = localized_team(turn, team_id) if requested else choose(
            turn, "My tasks" if personal else "Event tasks",
            "मेरे काम" if personal else "इवेंट के काम",
            "Mere tasks" if personal else "Event tasks",
        )
        if not rows:
            headline = scope + " · " + choose(turn, "No matching tasks.", "कोई मेल खाता काम नहीं मिला।", "Koi matching task nahi mila.")
        elif intent == Intent.TASK_LIST:
            headline = scope + " · " + choose(turn, f"{count} tasks.", f"{count} काम।", f"{count} tasks.")
        else:
            headline = scope + " · " + headline
    labels = [f'#{task["id"]} · {task["title"]} · {localized_team(turn, task["team"])}' for task in rows]
    return listed(draft, headline, rows, labels, [task["title"] for task in rows])
