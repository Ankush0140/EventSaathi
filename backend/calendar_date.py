"""Recognize calendar dates before the clock parser sees their numbers."""

from datetime import date
import re

MONTH_NAMES = (
    "january jan janvari janwari जनवरी",
    "february feb farvari farwari फरवरी फ़रवरी",
    "march mar maarch मार्च",
    "april apr aprail अप्रैल",
    "may मई",
    "june jun joon जून",
    "july jul julai जुलाई",
    "august aug agast अगस्त",
    "september sep sept sitambar सितम्बर सितंबर",
    "october oct aktubar october अक्टूबर अक्तूबर",
    "november nov navambar november नवंबर नवम्बर",
    "december dec disambar disember दिसम्बर दिसंबर दिसमबर",
)
MONTHS = {alias: month for month, names in enumerate(MONTH_NAMES, 1) for alias in names.split()}
ENGLISH_DAYS = (
    "one first", "two second", "three third", "four fourth", "five fifth", "six sixth", "seven seventh",
    "eight eighth", "nine ninth", "ten tenth", "eleven eleventh", "twelve twelfth", "thirteen thirteenth",
    "fourteen fourteenth", "fifteen fifteenth", "sixteen sixteenth", "seventeen seventeenth",
    "eighteen eighteenth", "nineteen nineteenth", "twenty twentieth",
)
DAY_NUMBERS = {
    alias: number for number, choices in enumerate(ENGLISH_DAYS, 1) for alias in choices.split()
}
for number, (cardinal, ordinal) in enumerate(zip(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine"),
    ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")
), 21):
    DAY_NUMBERS.update({f"twenty {cardinal}": number, f"twenty {ordinal}": number})
DAY_NUMBERS.update({"thirty": 30, "thirtieth": 30, "thirty one": 31, "thirty first": 31})
INDIAN_DAYS = (
    "ek एक", "do दो", "teen tin तीन", "char chaar चार", "paanch panch पाँच पांच",
    "chhe chhah छह", "saat सात", "aath आठ", "nau नौ", "das दस", "gyarah ग्यारह",
    "barah baarah बारह", "terah तेरह", "chaudah चौदह", "pandrah पंद्रह पन्द्रह", "solah सोलह",
    "satrah सत्रह", "atharah अठारह", "unnis उन्नीस", "bees बीस", "ikkees इक्कीस",
    "baees बाईस", "teis तेईस", "chaubees चौबीस", "pachis पच्चीस", "chhabbees छब्बीस",
    "sattais सत्ताईस", "atthais अट्ठाईस", "untees उनतीस", "tees तीस", "ikattis इकतीस",
)
DAY_NUMBERS.update({alias: number for number, choices in enumerate(INDIAN_DAYS, 1) for alias in choices.split()})

BOUNDARY = r"[\w\u0900-\u097f]"
MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
SPOKEN = "|".join(key.replace(" ", r"[\s-]+") for key in sorted(DAY_NUMBERS, key=len, reverse=True))
NUMBER = rf"(?:\d{{1,3}}(?:st|nd|rd|th|वीं|वां)?|{SPOKEN})"
LEAD = r"(?:(?:due by|by|on|for|before|date is|date|tareekh|tarikh|तारीख़|तारीख|दिनांक)\s+)?"
TAIL = r"(?:\s+(?:tareekh|tarikh|तारीख़|तारीख|को|ko|ke|के))?"
YEAR = r"(?:\s*,?\s+(?P<year>\d{4})(?!\d))?"
DAY_FIRST = rf"(?P<day>{NUMBER})\s+(?:(?:of|ki|की|tareekh|tarikh|तारीख़|तारीख)\s+)?(?P<month>{MONTH}){YEAR}"
MONTH_FIRST = rf"(?P<month>{MONTH})\s+(?:the\s+)?(?P<day>{NUMBER}){YEAR}"
NUMERIC = r"(?P<day>\d{1,2})[/.-](?P<month>\d{1,2})(?:[/.-](?P<year>\d{2}|\d{4}))?"
ISO = r"(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})"
# A written ordinal or an explicit date cue with an unfamiliar month is still a date request.
UNRECOGNIZED = (
    rf"(?<!{BOUNDARY})(?:due by|by|on|before|date is|date|tareekh|tarikh|तारीख़|तारीख|दिनांक)\s+(?:{MONTH})(?!{BOUNDARY})",
    rf"(?<!{BOUNDARY})(?:on\s+(?:the\s+)?|(?:date|tareekh|tarikh|तारीख़|तारीख|दिनांक)\s+)"
    rf"\d{{1,3}}(?:st|nd|rd|th)?(?:\s+of)?(?:\s+(?!(?:am|pm|baje|at|तक|बजे)(?!{BOUNDARY}))[a-z\u0900-\u097f]+)?",
    rf"(?<!{BOUNDARY})\d{{1,3}}(?:st|nd|rd|th)\s+(?:of\s+)?[a-z\u0900-\u097f]+(?=\s+(?:at|by|\d))",
    rf"(?<!{BOUNDARY})\d{{1,3}}\s+(?:jan[a-z]+|feb[a-z]+|mar[a-z]+|apr[a-z]+|"
    rf"jun[a-z]+|jul[a-z]+|aug[a-z]+|sep[a-z]+|oct[a-z]+|nov[a-z]+|dec[a-z]+|disa[a-z]+)"
    rf"(?=\s+(?:at|by|\d|shaam|subah|शाम|सुबह))",
)


def number(value):
    digits = re.match(r"\d+", value)
    return int(digits[0]) if digits else DAY_NUMBERS[re.sub(r"[\s-]+", " ", value.lower())]


def calendar_date(text, today):
    """Return the date span, interpreted day and whether clarification is required."""
    matches = []
    for pattern in (ISO, DAY_FIRST, MONTH_FIRST, NUMERIC):
        for match in re.finditer(rf"(?<!{BOUNDARY}){LEAD}(?:the\s+)?{pattern}(?!{BOUNDARY}){TAIL}", text, re.I):
            # A dotted clock (5.30 PM) belongs to the clock parser.
            if pattern == NUMERIC and "." in match[0] and not match["year"]:
                continue
            matches.append(match)
    if not matches:
        for pattern in UNRECOGNIZED:
            if match := re.search(pattern, text, re.I):
                return match.span(), None, True
        return None, None, False
    matches.sort(key=lambda match: (match.start(), -len(match[0])))
    first = matches[0]
    if any(match.start() >= first.end() for match in matches[1:]):
        return (first.start(), matches[-1].end()), None, True
    span = first.span()
    month = MONTHS.get(first["month"].lower()) if not first["month"].isdigit() else int(first["month"])
    day = number(first["day"])
    year = int(first["year"]) if first["year"] else today.year
    if first["year"] and len(first["year"]) == 2:
        year += 2000
    try:
        selected = date(year, month, day)
        if not first["year"] and selected < today:
            selected = date(year + 1, month, day)
    except ValueError:
        return span, None, True
    return span, selected, False
