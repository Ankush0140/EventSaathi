"""Deterministic command parsing for English, Hindi and mixed commands."""
from dataclasses import dataclass
from datetime import date, datetime
import re
import unicodedata

from .deadline import DATE_WORD, PART_OF_DAY, WORD, deadline
from .event import IST, TEAMS

DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
YES = {"yes", "yeah", "yep", "confirm", "yes please", "yes confirm", "yes go ahead", "go ahead", "okay confirm", "haan", "han", "ha", "haa",
       "ji haan", "haan ji", "haan karo", "haan kar do", "haan confirm", "haan confirm karo",
       "हाँ", "हां", "हा", "जी हाँ", "जी हां", "हाँ जी", "हां जी", "यस", "येस", "यस प्लीज", "कन्फर्म", "कंफर्म", "हाँ कर दो", "हां कर दो", "हाँ कन्फर्म करो", "हां कन्फर्म करो", "ठीक है"}
NO = {"no", "no thanks", "cancel", "cancel it", "stop", "nahin", "nahi", "na", "nahi cancel", "नहीं", "नही", "रद्द करो", "रद्द कर दो", "कैंसल", "cancel that", "never mind", "leave it", "rehne do", "rahne do", "नहीं रहने दो", "नही रहने दो", "रहने दो", "छोड़ दो", "chhod do", "nahi rehne do", "rehne dijiye", "रहने दीजिए", "रद्द करें", "नहीं कर दो", "मत करो", "mat karo", "cancel please", "do not proceed", "रहने दो जी"}
def is_confirmation(normalized):
    tokens = normalized.split()
    return normalized in YES or (len(tokens) > 1 and all(
        token in {"yes", "yeah", "haan", "han", "हाँ", "हां", "यस", "येस"} for token in tokens
    ))


COMPLETE = [
    r"^(?:please\s+)?(?:mark|set|मार्क)\s+(?P<title>.+?)\s+(?:(?:as|ऐज़|एज़|एज)\s+)?(?:completed|complete|done|कम्प्लीट|कंप्लीट|कम्प्लीटेड|कंप्लीटेड|पूरा)(?:\s+please)?$",
    r"^(?:please\s+)?(?:complete|finish)\s+(?P<title>.+)$",
    r"^(?P<title>.+?)\s+(?:is\s+)?(?:done|completed|complete|कम्प्लीट|कंप्लीट|कम्प्लीटेड|कंप्लीटेड|डन)$",
    r"^(?P<title>.+?)\s+(?:ko\s+|को\s+)?(?:complete|completed|done|कम्प्लीट|कंप्लीट|डन|poora|pura|poori|puri|पूरा|पूरी|पूरे|पूर्ण)\s+(?:mark karo|mark kar do|मार्क करो|मार्क कर दो|karo|करो|kar do|ho gay[ai]|ho chuk[ai] hai|कर दो|हो गया(?: है)?|हो गई(?: है)?|हो चुका है|हो चुकी है|दर्ज करो)$",
    r"^(?P<title>.+?)\s+(?:ho gay[ai]|ho chuk[ai] hai|हो गया|हो गई|हो चुका है|हो चुकी है)$",
]
GENERIC_TITLES = {"task", "a task", "work", "event task", "for", "to", "kaam", "काम", "कार्य", "टास्क"}


@dataclass(frozen=True)
class Command:
    title: str | None = None
    team: str | None = None
    due_at: str | None = None
    time_options: tuple[str, ...] = ()
    team_conflict: bool = False
    calendar_day: date | None = None
    date_error: bool = False
    has_day: bool = False


def clean(text):
    text = unicodedata.normalize("NFKC", text).translate(DIGITS).replace("\u200c", "").replace("\u200d", "")
    return re.sub(r"\s+", " ", text).strip()


def words(text):
    text = re.sub(r"[^\w\u0900-\u097f\s]", " ", clean(text).lower())
    return " ".join(text.replace("।", " ").split())


# Match common event vocabulary across transcripts that switch scripts between turns.
TITLE_TERMS = {
    "stage decoration": ("स्टेज डेकोरेशन", "मंच की सजावट", "manch ki sajawat", "manch ki sajavat"),
    "sound check": ("साउंड चेक", "साउंड check", "sound चेक", "ध्वनि जाँच", "soundcheck"),
    "main stage": ("मेन स्टेज", "मुख्य मंच", "mukhya manch"),
    "green room": ("ग्रीन रूम",),
    "registration desk": ("रजिस्ट्रेशन डेस्क", "पंजीकरण डेस्क"),
    "welcome kits": ("वेलकम किट्स", "वेलकम किट"),
    "backstage passes": ("बैकस्टेज पास",),
}
TITLE_ALIASES = {
    variant: title for title, variants in TITLE_TERMS.items() for variant in variants
}
TITLE_ALIAS_PATTERN = re.compile(
    r"(?<!\S)(?:" + "|".join(re.escape(variant) for variant in TITLE_ALIASES) + r")(?!\S)"
)


def task_key(text):
    return TITLE_ALIAS_PATTERN.sub(lambda match: TITLE_ALIASES[match[0]], words(text))


def team_mentions(text, catalog=TEAMS):
    candidates = []
    for team in catalog:
        if not team['aliases']:
            continue
        aliases = "|".join(re.escape(alias) for alias in sorted(team["aliases"], key=len, reverse=True))
        pattern = rf"(?<!{WORD})(?:{aliases})(?!{WORD})"
        for match in re.finditer(pattern, text, re.I):
            before = text[:match.start()]
            after = text[match.end():]
            explicit = bool(
                re.search(r"(?:\bto|\bfor|को|के लिए)\s+(?:the\s+)?$", before, re.I)
                or re.match(r"\s*(?:ko\b|को|के लिए|[,:-]|will\s|can\s)", after, re.I)
            )
            candidates.append((team["id"], match.start(), match.end(), explicit))
    explicit = [candidate for candidate in candidates if candidate[3]]
    if not explicit:
        return candidates
    linked = list(explicit)
    for candidate in candidates:
        for selected in explicit:
            if candidate == selected:
                continue
            left, right = sorted((candidate, selected), key=lambda match: match[1])
            if re.fullmatch(r"\s*(?:,|and|or|&|aur|ya|और|या)\s*", text[left[2]:right[1]], re.I):
                if candidate not in linked:
                    linked.append(candidate)
                break
    return linked


HINDI_ASSIGNMENT = (
    rf"(?<!{WORD})(?:(?:का|की|के)\s+)?(?:काम|कार्य|ज़िम्मेदारी|जिम्मेदारी)\s+"
    rf"(?:दे\s+दो|देना\s+है|सौंप\s+दो|सौंपना\s+है|असाइन\s+(?:करो|कर\s+दो|करना\s+है))(?!{WORD})"
)


def strip_title(text):
    text = re.sub(HINDI_ASSIGNMENT, " ", text)
    text = re.sub(DATE_WORD + rf"|(?<!{WORD}){PART_OF_DAY}(?!{WORD})", " ", text, flags=re.I)
    text = re.sub(
        r"\b(?:complete karna hai|poora karna hai|pura karna hai|ho jana chahiye|karna hai|kar do|assign karo|assign kar do|asign karo|asain karo|saunp do|saump do|"
        r"assigned to|has to be completed|needs to be completed|to be completed|"
        r"should be completed|needs to be done|due|deadline|tak)\b"
        r"|(?:पूरा करना है|(?:कम्प्लीट|कंप्लीट|कम्पलीट|कंपलीट|पूर्ण) करना है|करना है|असाइन कर दो|असाइन करो|असाइन करना है|सौंप दो|सौंप दें|सौंपो|कर दो)"
        rf"|(?<!{WORD})तक(?!{WORD})",
        " ", text, flags=re.I,
    )
    text = re.sub(r"^(?:(?:please|कृपया|can you|could you)\s+)?(?:set up|assign|create|add|make|schedule)(?=\s|$)\s*(?:(?:(?:a|an|new)\s+)*(?:task|assignment)(?=\s|$)\s*(?:(?:for|to)\s+)?)?", "", text, flags=re.I)
    text = re.sub(r"^(?:(?:कृपया|एक|नया|ek|naya)\s+)*(?:(?:काम|टास्क|कार्य)\s+(?:बनाओ|बनाइए|जोड़ो|जोड़ें|असाइन करो)|(?:kaam|task)\s+(?:banao|bana do|jodo))\s*", "", text, flags=re.I)
    text = re.sub(r"^(?:please\s+|कृपया\s+)|\s+(?:to|for|by|at|before|the|and|or|aur|ko|team|assign|complete|please|को|और|या|टीम|असाइन)$", "", text.strip(" ,.-:;।"), flags=re.I)
    return clean(text).strip(" ,.-:;।")


def completion_title(text):
    if re.match(r"^(?:what|who|why|when|how|is|was|kya|क्या|कौन|क्यों)\s", text, re.I):
        return None
    for pattern in COMPLETE:
        match = re.fullmatch(pattern, text, re.I)
        if match:
            title = re.sub(r"\s+(?:ko|को)$", "", match["title"], flags=re.I)
            return title if words(title) not in GENERIC_TITLES else ""
    return None


def parse(text, now, reference_day=None, *, catalog=TEAMS):
    text = clean(text).rstrip(".!?। ")
    parsed_time = deadline(text, now, reference_day)
    mentions = team_mentions(text, catalog)
    teams = {candidate[0] for candidate in mentions}
    spans = [span for span in (parsed_time.span, parsed_time.date_span) if span]
    for _, start, end, _ in mentions:
        before = re.search(r"(?:\bto|\bfor|को|के लिए)\s+(?:the\s+)?$", text[:start], re.I)
        after = re.match(r"\s*(?:ko\b|को|के लिए)", text[end:], re.I)
        spans.append((before.start() if before else start, end + (after.end() if after else 0)))
    # Apply all spans against the original offsets, even when a team and a time touch.
    excluded = {index for start, end in spans for index in range(start, end)}
    title = strip_title("".join(" " if index in excluded else char for index, char in enumerate(text)))
    if words(title) in GENERIC_TITLES or not any(char.isalpha() for char in title):
        title = None
    team = next(iter(teams)) if len(teams) == 1 else None
    return Command(title=title, team=team, due_at=parsed_time.due_at,
                   time_options=parsed_time.options, team_conflict=len(teams) > 1,
                   calendar_day=parsed_time.calendar_day, date_error=parsed_time.date_error,
                   has_day=bool(parsed_time.date_span or re.search(DATE_WORD, text, re.I)))


def spoken_deadline(value, now, language):
    due = datetime.fromisoformat(value).astimezone(IST)
    hour = due.hour % 12 or 12
    clock = f"{hour}:{due.minute:02d}"
    days = (due.date() - now.astimezone(IST).date()).days
    if language in {"hi", "hinglish"}:
        day = {0: "आज", 1: "कल"}.get(days, due.strftime("%d/%m/%Y" if due.year != now.astimezone(IST).year else "%d/%m"))
        period = ("सुबह" if 4 <= due.hour < 12 else "दोपहर" if 12 <= due.hour < 16
                  else "शाम" if 16 <= due.hour < 21 else "रात")
        if language == "hi":
            return f"{day} {period} {clock} बजे"
        roman_day = {"आज": "aaj", "कल": "kal"}.get(day, day)
        roman_period = {"सुबह": "subah", "दोपहर": "dopahar", "शाम": "shaam", "रात": "raat"}[period]
        return f"{roman_day} {roman_period} {clock} baje"
    day = {0: "today", 1: "tomorrow"}.get(days, due.strftime("%d %b %Y" if due.year != now.astimezone(IST).year else "%d %b"))
    return f"{day} at {clock} {'AM' if due.hour < 12 else 'PM'}"
