"""Route a transcript before attempting to interpret task details."""
from dataclasses import dataclass
from enum import StrEnum
import re

from .deadline import WORD
from .event import TEAMS
from .parser import HINDI_ASSIGNMENT, NO, clean, completion_title, is_confirmation, team_mentions, words


class Intent(StrEnum):
    CREATE = "create"
    COMPLETE = "complete"
    START = "start"
    ISSUE = "report_issue"
    MY_PENDING = "my_pending"
    TASK_LIST = "list_tasks"
    OVERDUE = "overdue"
    BRIEFING = "briefing"
    PENDING = "list_pending"
    COMPLETED = "list_completed"
    PROGRESS = "event_progress"
    ITINERARY = "today_itinerary"
    CONFIRM = "confirm"
    CANCEL = "cancel"
    CORRECT = "correct"
    EDIT = "edit"
    DELETE = "delete"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Instruction:
    intent: Intent
    value: str = ""
    today: bool = False
    priority: str = "normal"
    team_ids: tuple[str, ...] | None = None
    personal: bool = False


def bounded(pattern):
    return rf"(?<!{WORD})(?:{pattern})(?!{WORD})"


TODAY = bounded(r"today|todays|aaj|aj|आज")
READ = bounded(r"show|list|tell|give|display|read|check|what(?:s| is| are)?|how|batao|bataiye|dikhao|dikhaiye|sunao|बताओ|बताइए|बताएं|दिखाओ|दिखाइए|दिखाएं|सुनाओ|क्या|कितन[ेीा]")
TASKS = bounded(r"tasks?|kaam|kam|टास्क(?:्स)?|काम|कार्य")
PENDING = bounded(r"pending|open|outstanding|remaining|not completed|not done|left|baaki|baki|adhur[ae]|पेंडिंग|पेन्डिंग|बाकी|बाक़ी|अधूरे|लंबित|शेष|बचे हुए")
COMPLETED = bounded(r"completed|done|finished|poore|pure|complete|कंप्लीट(?:ेड)?|कम्प्लीट(?:ेड)?|पूरे|पूर्ण|सम्पन्न|संपन्न")
PROGRESS = bounded(r"progress|status|pragati|प्रगति|स्टेटस|प्रोग्रेस|कितना काम (?:पूरा )?हुआ|kitna kaam (?:poora |pura )?hua|how much (?:of the )?work is done")
ITINERARY = bounded(r"itinerary|schedule|agenda|run of show|karyakram|कार्यक्रम|शेड्यूल|इटिनरेरी|एजेंडा")

CREATE_PREFIX = re.compile(
    rf"^(?:(?:please|कृपया|can you|could you)\s+)?(?:assign(?:\s|$)|(?:create|add|schedule|make)\s+(?:(?:a|an|new)\s+)*(?:task|assignment)(?!{WORD})"
    rf"|set up a task\b|(?:असाइन करो|असाइन कर दो|सौंप दो)(?!{WORD})|(?:(?:एक|नया)\s+)*(?:टास्क|कार्य|काम)\s+(?:बनाओ|बनाइए|जोड़ो|जोड़ें|असाइन करो)"
    rf"|(?:(?:ek|naya)\s+)*(?:task|kaam)\s+(?:banao|bana do|jodo))",
    re.I,
)
CREATE_SUFFIX = bounded(r"assign karo|assign kar do|asign karo|asain karo|saunp do|saump do|असाइन करो|असाइन कर दो|असाइन करना है|सौंप दो|सौंप दें|सौंपो")
TEAM_CUE = bounded(r"teams?|crews?|टीम|दल")
PERSONAL = bounded(r"my|mere|mera|meri|मेरे|मेरा|मेरी")
PROGRESS_QUESTION = bounded(r"कितना काम (?:पूरा )?हुआ|kitna kaam (?:poora |pura )?hua|how much (?:of the )?work is done")

CORRECT = re.compile(
    r"^(?:(?:please|कृपया)\s+)?(?:correct(?:\s+(?:that|it|my last instruction))?|actually|make it|"
    r"rename(?:\s+(?:it|task))?\s+to|change (?:the )?(?:deadline|time|team|title|task name)(?:\s+to)?|"
    r"(?:deadline|time|team|naam)(?:\s+ko)?\s+(?:change karo|badlo)|sudhar[oa]|badal do|"
    r"(?:समय|समय सीमा|टीम|नाम)\s+(?:बदलो|बदल दो|बदलें)|सही करो|सुधारो|बदल दो)(?=\s|$|[,.:])",
    re.I,
)
MANAGEMENT_PREFIX = re.compile(
    r"^(?:(?:please|कृपया)\s+)?(?P<action>edit|update|change|delete|remove|एडिट|अपडेट|बदलो|हटाओ|डिलीट)\s+(?P<target>.+)$",
    re.I,
)
MANAGEMENT_SUFFIX = re.compile(
    r"^(?P<target>.+?)\s+(?:ko\s+|को\s+)?(?P<action>edit karo|update karo|delete karo|hata do|hatao|"
    r"एडिट करो|बदलो|हटाओ|हटा दो|डिलीट करो)$",
    re.I,
)
DELETE_WORDS = {"delete", "remove", "हटाओ", "डिलीट", "delete karo", "hata do", "hatao", "हटा दो", "डिलीट करो"}
SHORT_QUERY = re.compile(
    r"^(?:(?:please|aaj ke|aaj ka|aaj ki|आज के|आज का|आज की|today s|todays|today|event)\s+)*"
    r"(?:(?:pending|completed|open|remaining|done|baaki|baki|पेंडिंग|बाकी|पूरे|पूर्ण)\s+(?:tasks?|काम|टास्क|kaam)"
    r"|(?:event\s+)?(?:progress|status|प्रगति|प्रोग्रेस|itinerary|schedule|agenda|कार्यक्रम|शेड्यूल))$"
)
NON_INSTRUCTION = re.compile(
        r"^(?:don t|do not|please don t|please do not|mat|मत|i said|he said|she said|they said|"
        r"someone said|you said|usne kaha|उसने कहा|मैंने कहा)(?=\s|$)"
    )


START = (
    re.compile(r"^(?:please\s+)?mark (?P<title>.+?) (?:as )?in progress$", re.I),
    re.compile(r"^(?P<title>.+?) (?:start ho gay[ai]|shuru ho gay[ai]|शुरू हो ग(?:या|ई)(?: है)?)$", re.I),
)
ISSUE_PREFIX = re.compile(r"^(?:please )?report (?:(?:an?|the) )?(?:(urgent|high|normal|low) )?issue(?:[ :,]+|$)", re.I)
ISSUE_SUFFIX = re.compile(r"(?:[ ,:]|^)(?:(urgent|high|normal|low) )?(?:issue report karo|इश्यू रिपोर्ट करो|समस्या दर्ज करो)$", re.I)


# Interpret query cues without altering task titles, event names, or deadline text.
QUERY_WORD_ALIASES = {
    "शो": "show", "लिस्ट": "list", "चेक": "check", "टास्क": "task", "टास्क्स": "tasks",
    "पेंडिंग": "pending", "पेन्डिंग": "pending",
    "कम्प्लीटेड": "completed", "कंप्लीटेड": "completed", "कम्पलीटेड": "completed", "कंपलीटेड": "completed",
    "इवेंट": "event", "इवेन्ट": "event", "प्रोग्रेस": "progress",
    "शेड्यूल": "schedule", "शेडूल": "schedule",
}


def task_list_instruction(raw, normalized, catalog, today):
    matches = tuple(sorted({team for team, *_ in team_mentions(raw, catalog)}))
    team_ids = matches if matches or re.search(TEAM_CUE, normalized) else None
    personal = bool(re.search(PERSONAL, normalized))
    if re.search(bounded(r"overdue|late|ओवरड्यू|देर वाले"), normalized):
        return Instruction(Intent.OVERDUE, today=today, team_ids=team_ids, personal=personal)
    if re.search(PENDING, normalized):
        return Instruction(Intent.MY_PENDING if personal else Intent.PENDING, today=today, team_ids=team_ids)
    if re.search(COMPLETED, normalized):
        return Instruction(Intent.COMPLETED, today=today, team_ids=team_ids, personal=personal)
    if re.search(PROGRESS, normalized):
        return Instruction(Intent.PROGRESS)
    remainder = re.sub(rf"{READ}|{TASKS}|{TODAY}|{PERSONAL}", " ", normalized)
    if team_ids is None and set(remainder.split()) - {"please", "me", "all", "the", "s", "कृपया", "के", "का", "की"}:
        team_ids = ()
    return Instruction(Intent.TASK_LIST, today=today, team_ids=team_ids, personal=personal)


def classify(text, catalog=TEAMS):
    raw = clean(text).strip(" .,!?।")
    normalized = words(raw)
    if normalized in NO:
        return Instruction(Intent.CANCEL)
    if is_confirmation(normalized):
        return Instruction(Intent.CONFIRM)
    if not normalized or NON_INSTRUCTION.search(normalized):
        return Instruction(Intent.UNKNOWN)
    if match := ISSUE_PREFIX.match(raw):
        return Instruction(Intent.ISSUE, raw[match.end():], priority=match[1] or "normal")
    if match := ISSUE_SUFFIX.search(raw):
        return Instruction(Intent.ISSUE, raw[:match.start()].strip(" ,:"), priority=match[1] or "normal")
    for pattern in START:
        if match := pattern.fullmatch(raw):
            return Instruction(Intent.START, match["title"])
    if match := CORRECT.match(raw):
        return Instruction(Intent.CORRECT, raw[match.end():].strip(" ,.:"))
    if match := MANAGEMENT_PREFIX.fullmatch(raw) or MANAGEMENT_SUFFIX.fullmatch(raw):
        intent = Intent.DELETE if words(match["action"]) in DELETE_WORDS else Intent.EDIT
        return Instruction(intent, match["target"].strip())
    if CREATE_PREFIX.match(raw) or re.search(HINDI_ASSIGNMENT, raw) or (
        re.search(CREATE_SUFFIX, raw, re.I) and (re.search(TEAM_CUE, normalized) or re.search(TASKS, normalized) or team_mentions(raw, catalog))
    ):
        return Instruction(Intent.CREATE, raw)

    normalized = " ".join(QUERY_WORD_ALIASES.get(word, word) for word in normalized.split())
    is_query = bool(re.search(READ, normalized) or SHORT_QUERY.fullmatch(normalized) or re.search(PROGRESS_QUESTION, normalized))
    if is_query:
        today = bool(re.search(TODAY, normalized))
        if re.search(bounded(r"briefing|brief|ब्रीफिंग"), normalized):
            return Instruction(Intent.BRIEFING, today=True)
        if re.search(TASKS, normalized):
            return task_list_instruction(raw, normalized, catalog, today)
        if re.search(ITINERARY, normalized):
            return Instruction(Intent.ITINERARY, today=True)
        if re.search(PROGRESS, normalized):
            return Instruction(Intent.PROGRESS)

    if (title := completion_title(raw)) is not None:
        return Instruction(Intent.COMPLETE, title)
    return Instruction(Intent.UNKNOWN)
