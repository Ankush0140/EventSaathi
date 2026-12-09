"""Resolve explicit voice event references against the signed-in user's memberships."""

import re
from types import SimpleNamespace

from .auth import event_access, user_events
from .event_management import select_event
from .intent import Intent, classify
from .parser import words
from .replies import read_query, reply

SWITCH = (
    re.compile(r"^(?:please )?(?:switch|go|change) to (?:the event )?(.+)$"),
    re.compile(r"^(.+?) (?:par|pe|पर|पे|में) (?:switch karo|switch kar do|जाओ|स्विच करो|स्विच करें)$"),
    re.compile(r"^(?:switch karo|स्विच करो|स्विच करें) (.+)$"),
)
READ = (
    re.compile(r"^(.+?) (?:ke|ka|ki|के|का|की) (.+)$"),
    re.compile(r"^(.+?) (?:for|in|of) (?:the event )?(.+)$"),
)
QUERIES = {Intent.TASK_LIST, Intent.PENDING, Intent.COMPLETED, Intent.PROGRESS, Intent.ITINERARY, Intent.MY_PENDING, Intent.OVERDUE, Intent.BRIEFING}


def event_words(text):
    return words(text.replace("&", " and ")).casefold()


def event_reference(text, catalog=()):
    text = event_words(text)
    for pattern in SWITCH:
        if match := pattern.fullmatch(text):
            return match[1], None
    for index, pattern in enumerate(READ):
        if match := pattern.fullmatch(text):
            name, query = (match[1], match[2]) if index == 0 else (match[2], match[1])
            detected = classify(query)
            if detected.intent in QUERIES and classify(text).intent not in {Intent.CREATE, Intent.COMPLETE, Intent.EDIT, Intent.DELETE, Intent.START, Intent.ISSUE}:
                if name in {"aaj", "aj", "आज", "today", "event", "this event", "the event", "current event", "इवेंट", "इस इवेंट", "इवेंट की", "kal", "कल", "mere", "मेरे"}:
                    return None
                explicit_event = index == 1 and match[0][len(query):].startswith(
                    (" for the event ", " in the event ", " of the event ")
                )
                team_names = {words(alias) for team in catalog for alias in team["aliases"]}
                if not explicit_event and (name in team_names or re.search(r"(?:^| )(?:team|crew|टीम|दल)$", name)):
                    return None
                return name, query
    return None


def handle_event_reference(db, store, turn, user, session, now, reference):
    if reference is None:
        return None
    name, query = reference
    options = [(event, event_words(event["name"])) for event in user_events(db, user["id"])]
    exact = [event for event, key in options if key == name]
    matches = exact or [event for event, key in options if f" {name} " in f" {key} "]
    intent = classify(query).intent.value if query else "switch_event"
    if not matches:
        return reply(turn, "unknown", "I couldn’t match that event. Choose an event in My Events.",
                     "यह इवेंट नहीं मिला। My Events में कोई इवेंट चुनें।",
                     "Yeh event nahi mila. My Events se event chuniye.", intent=intent, keep_draft=True)
    if len(matches) > 1:
        labels = ", ".join(event["name"] for event in matches[:5])
        return reply(turn, "clarify_event", f"Which event did you mean? Choose in My Events: {labels}.",
                     f"आपका मतलब कौन सा इवेंट है? My Events में चुनें: {labels}।",
                     f"Kaunsa event? My Events mein chuniye: {labels}.", intent=intent, keep_draft=True)
    target = matches[0]
    access = event_access(db, target["id"], user["id"])
    if query:
        context = SimpleNamespace(language=turn.language, access=access, teams=store.team_catalog(db, access.event_id))
        instruction = classify(query, context.teams.values())
        result = read_query(db, context, instruction, now, None)
        label = f'{target["name"]} · '
        result["spoken"] = label + result.get("spoken", result["message"])
        result["message"] = label + result["message"]
        return {**result, "intent": intent, "keep_draft": True}
    select_event(db, session, target["id"], turn.workspace_id, reset=True)
    label = target["name"]
    return reply(turn, "switched_event", f"Switched to {label}.", f"{label} इवेंट खोल दिया।",
                 f"{label} event khol diya.", intent=intent, switch_event_id=target["id"])
