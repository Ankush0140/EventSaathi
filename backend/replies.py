"""Localized conversation and database-backed readouts."""
from datetime import datetime

from .event import IST
from .intent import Intent
from .parser import spoken_deadline
from .store import Store


def choose(turn, english, hindi, hinglish):
    return {"en": english, "hi": hindi, "hinglish": hinglish}[turn.language]


def reply(turn, kind, english, hindi, hinglish, draft=None, **extra):
    return {"kind": kind, "message": choose(turn, english, hindi, hinglish), "draft": draft, **extra}


def localized_team(turn, team_id):
    entry = turn.teams[team_id]
    return choose(turn, entry["name"], entry["hindi"] or entry["name"], entry["name"])


def unknown(turn, draft):
    return reply(
        turn, "unknown",
        "I didn’t catch a supported command. Ask for pending or completed tasks, event progress, or today’s schedule. You can also assign, complete, edit, or delete a task. Please try again.",
        "यह निर्देश समझ नहीं आया। आप बाकी या पूरे काम, इवेंट की प्रगति या आज का कार्यक्रम पूछ सकते हैं। काम सौंपने, पूरा करने, बदलने या हटाने का निर्देश भी दे सकते हैं। फिर से बोलिए।",
        "Yeh command samajh nahi aayi. Pending ya completed tasks, event progress ya aaj ka schedule poochhiye. Task assign, complete, edit ya delete bhi kar sakte hain. Phir se boliye.",
        draft,
    )


def listed(draft, headline, rows, labels, speech_labels):
    if not rows:
        return {"kind": "result", "message": headline, "spoken": headline, "draft": draft, "items": []}
    spoken = headline + " " + ". ".join(label[:90] for label in speech_labels[:3]) + "."
    return {"kind": "result", "message": "\n".join([headline, *labels]), "spoken": spoken, "draft": draft, "items": rows}


def is_overdue(task, now):
    return task["status"] != "completed" and datetime.fromisoformat(task["due_at"]).astimezone(IST) < now.astimezone(IST)


def read_query(db, turn, instruction, now, draft):
    intent = instruction.intent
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

    tasks = Store.read_tasks(db, turn.access.event_id,
                             team_id=None if turn.access.manager else turn.access.team_id, include_version=True)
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
    if intent == Intent.MY_PENDING:
        tasks = [task for task in tasks if task["assignee_user_id"] == turn.access.user_id or (
            not turn.access.manager and task["assignee_user_id"] is None)]
    if intent == Intent.OVERDUE:
        tasks = [task for task in tasks if is_overdue(task, now)]
    date_field = "completed_at" if is_completed else "due_at"
    rows = [task for task in tasks if (task["status"] == "completed") == is_completed and (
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
    labels = [f'#{task["id"]} · {task["title"]} · {localized_team(turn, task["team"])}' for task in rows]
    return listed(draft, headline, rows, labels, [task["title"] for task in rows])
