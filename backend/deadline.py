"""Interpret natural clock phrases as Asia/Kolkata deadlines."""
from dataclasses import dataclass
from datetime import date, timedelta
import re

from .calendar_date import calendar_date
from .event import IST, demo_time

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chhah": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6,
    "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12,
}
WORD = r"[\w\u0900-\u0963\u0966-\u097f]"
AM = r"(?:a\.?\s*m\.?|ए\s*\.?\s*एम|ऐ\s*\.?\s*एम)"
PM = r"(?:p\.?\s*m\.?|पी\s*\.?\s*एम)"
PERIOD = rf"(?:{AM}|{PM})"
MORNING = r"(?:(?:in the |this )?morning|subah|subha|savere|सुबह|सवेरे|प्रातः)"
AFTERNOON = r"(?:(?:in the |this )?afternoon|dopahar|dopehar|दोपहर|दुपहर)"
EVENING = r"(?:(?:in the |this )?evening|shaam|sham|शाम|संध्या)"
NIGHT = r"(?:at night|tonight|raat|rat|रात|रात्रि)"
PART_OF_DAY = rf"(?:{MORNING}|{AFTERNOON}|{EVENING}|{NIGHT})"
LOCAL_DAY_PART = r"this (?:morning|afternoon|evening)|tonight"
DAY = r"(?:today|tomorrow|aaj|aj|kal|आज|कल)"
DATE_WORD = rf"(?<!{WORD}){DAY}(?!{WORD})"

HOUR = r"(?:\d{1,2}|" + "|".join(NUMBER_WORDS) + ")"
CLOCK = rf"(?P<hour>{HOUR})(?:\s*[:.]\s*(?P<minute>\d{{2}}))?(?!\d|[:.]\s*\d)(?:\s+o['’]clock\b)?"
BAJE = r"(?:baje|bajey|bajay|bje|बजे|बजकर)"
PREFIX = rf"(?:(?:{DAY})\s+)?(?:(?P<part>{PART_OF_DAY})\s+(?:(?:ke|के)\s+)?)?"
SUFFIX = rf"(?:\s+(?P<after>{PART_OF_DAY})(?!{WORD}))?(?:\s+{DAY}(?!{WORD}))?"
PERIOD_SEPARATOR = r"\s*(?:,\s*)?"
PERIOD_MARK = rf"(?P<period>{PERIOD})(?!{WORD})"
LEAD = r"(?:due\s+by|by|before|at)"
LIMIT = rf"(?:\s*(?:tak|तक)(?!{WORD}))?"
TIME_PATTERNS = [
    rf"(?<!{WORD})(?:{LEAD}\s+)?{PREFIX}{CLOCK}\s*(?:{PERIOD_MARK}\s*)?{BAJE}(?!{WORD})(?:\s*(?P<late_period>{PERIOD})(?!{WORD}))?{LIMIT}{SUFFIX}",
    rf"(?<!{WORD})(?:{LEAD}\s+)?{PREFIX}{CLOCK}{PERIOD_SEPARATOR}{PERIOD_MARK}(?:\s*{BAJE}(?!{WORD}))?{LIMIT}{SUFFIX}",
    rf"(?<!{WORD}){LEAD}\s+{PREFIX}{CLOCK}(?:{PERIOD_SEPARATOR}{PERIOD_MARK})?(?!{WORD}){SUFFIX}",
    rf"(?<!{WORD}){PREFIX}(?P<hour>\d{{1,2}}):(?P<minute>\d{{2}})(?!{WORD}){SUFFIX}",
    rf"^{PREFIX}{CLOCK}(?:{PERIOD_SEPARATOR}{PERIOD_MARK})?{SUFFIX}$",
]


@dataclass(frozen=True)
class Deadline:
    span: tuple[int, int] | None = None
    due_at: str | None = None
    options: tuple[str, ...] = ()
    date_span: tuple[int, int] | None = None
    calendar_day: date | None = None
    date_error: bool = False


def day_part_period(part, hour):
    if re.fullmatch(MORNING, part, re.I):
        return "am"
    if re.fullmatch(NIGHT, part, re.I):
        return "am" if hour % 12 <= 4 and hour <= 12 else "pm"
    return "pm"


def clock_deadline(text, today, reference_day=None, explicit_day=None):
    for pattern in TIME_PATTERNS:
        match = re.search(pattern, text, re.I)
        if not match:
            continue
        parts = match.groupdict()
        raw = match["hour"].lower()
        hour = int(raw) if raw.isdigit() else NUMBER_WORDS[raw]
        minute = int(parts.get("minute") or 0)
        if hour > 23 or minute > 59:
            return Deadline(match.span())

        day_match = re.search(DATE_WORD, match[0], re.I) or re.search(DATE_WORD, text, re.I)
        part_today = any(
            re.fullmatch(LOCAL_DAY_PART, part, re.I)
            for part in (parts.get("part"), parts.get("after")) if part
        )
        day = explicit_day or (today if day_match or part_today else reference_day or today)
        if not explicit_day and day_match and day_match[0].lower() in {"tomorrow", "kal", "कल"}:
            day += timedelta(days=1)

        markers = [parts[key] for key in ("period", "late_period") if parts.get(key)]
        day_parts = [parts[key] for key in ("part", "after") if parts.get(key)]
        hints = [day_part_period(part, hour) for part in day_parts]
        hints.extend("pm" if re.fullmatch(PM, marker, re.I) else "am" for marker in markers)
        if len(set(hints)) > 1:
            return Deadline(match.span())

        explicit_24h = hour == 0 or hour > 12 or (not hints and raw.startswith("0") and parts.get("minute"))
        if explicit_24h:
            if markers or (hints and hints[0] != ("pm" if hour >= 12 else "am")):
                return Deadline(match.span())
            return Deadline(match.span(), demo_time(day, hour, minute).isoformat())
        hour %= 12
        if hints:
            if not explicit_day and hints[0] == "am" and any(re.fullmatch(NIGHT, part, re.I) for part in day_parts):
                day += timedelta(days=1)
            hour += 12 if hints[0] == "pm" else 0
            return Deadline(match.span(), demo_time(day, hour, minute).isoformat())
        return Deadline(match.span(), options=tuple(
            demo_time(day, candidate, minute).isoformat() for candidate in (hour, hour + 12)
        ))
    return Deadline()


def deadline(text, now, reference_day=None):
    today = now.astimezone(IST).date()
    span, day, error = calendar_date(text, today)
    masked = text if span is None else text[:span[0]] + " " * (span[1] - span[0]) + text[span[1]:]
    # Recognize a bare time after the date was masked without shifting the original offsets.
    stripped = masked.strip()
    offset = len(masked) - len(masked.lstrip())
    clock = clock_deadline(stripped, today, reference_day, day)
    clock_span = tuple(position + offset for position in clock.span) if clock.span else None
    if day and re.search(DATE_WORD, masked, re.I):
        relative = re.search(DATE_WORD, masked, re.I)[0].lower()
        relative_day = today + timedelta(days=int(relative in {"tomorrow", "kal", "कल"}))
        error = day != relative_day
    return Deadline(clock_span, None if error else clock.due_at, () if error else clock.options, span, day, error)


def period_answer(text, options, now):
    """Resolve a period-only answer against the original clock time and day."""
    text = text.casefold().strip(" .!?।,")
    text = re.sub(r"^(?:it's|it is|i mean|yes|haan|हाँ|हां)\s*,?\s+", "", text)
    text = re.sub(r"\s+(?:please|wala|waala|ka|ke|वाला|का|के)$", "", text)
    if re.fullmatch(rf"(?:{AM}|{MORNING})", text, re.I):
        chosen = options[0]
    elif re.fullmatch(rf"(?:{PM}|{AFTERNOON}|{EVENING}|{NIGHT})", text, re.I):
        chosen = options[1]
    else:
        return None
    if re.fullmatch(LOCAL_DAY_PART, text, re.I):
        return now.astimezone(IST).date().isoformat() + chosen[10:]
    return chosen


def candidate_day(options):
    return date.fromisoformat(options[0][:10]) if options else None
