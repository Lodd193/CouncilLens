"""Check what the AI model wrote against the saved minutes, using ordinary code.

A claim is kept only if:

- its quote is in the agenda item it points to, word for word
- every date and figure in it is in that item
- it contains no web or email address

These checks have limits, and passing them does not make a claim true:

- A claim can say the opposite of the minutes, or misread them, beside a true quote.
- Instructions planted in the minutes are part of the minutes, so they can be quoted too.

That is why the app shows the council's whole sentence beside each claim. Steps 6 and 7 of
PLAN.md measure how often these two things happen.
"""

import re
from decimal import Decimal

from modules.records import Record

# The number of words allowed in a quote. The prompts give the model the same numbers. A
# shorter quote proves little, and a longer one does not point the reader anywhere.
SHORTEST_QUOTE = 5
LONGEST_QUOTE = 40


# Quotes

QUOTE_MARKS = ("'‘’", '"“”')


def word_pattern(word: str) -> str:
    """Return a pattern that finds a word whatever style of quotation mark it uses."""
    return "".join(
        next((f"[{marks}]" for marks in QUOTE_MARKS if letter in marks), re.escape(letter))
        for letter in word
    )


def whole_sentences(text: str, start: int, end: int) -> str:
    """Widen part of a text to the sentences it sits in.

    A quote can start just after a word such as "not". The whole sentence shows it.
    """
    breaks = [found.end() for found in re.finditer(r"[.!?]\s+|\n", text[:start])]
    # Looking from the last character notices a quote that already ends its sentence.
    finish = re.search(r"[.!?](?=\s|$)|\n", text[end - 1 :])
    stop = end - 1 + finish.end() if finish else len(text)
    return " ".join(text[breaks[-1] if breaks else 0 : stop].split())


def find_passage(quote: str, record: Record) -> str | None:
    """Return the council's own sentences that hold a quote, or None if it is not there.

    Spacing, capitals and the style of quotation marks may differ. Nothing else may. The
    minutes and the decision are searched separately, so a quote cannot run across both.
    """
    words = quote.split()
    if not 0 < len(words) <= LONGEST_QUOTE:
        return None
    # The quote must not start or stop partway through a word or a number such as 15,000.
    pattern = r"(?<!\w)(?<!\d[.,])" + r"\s+".join(map(word_pattern, words)) + r"(?!\w)(?![.,]\d)"
    for text in (record["minutes_text"].strip(), record["decision_text"].strip()):
        found = re.search(pattern, text, re.IGNORECASE)
        # A short quote only counts if it is the whole text, such as "Noted."
        if found and (len(words) >= SHORTEST_QUOTE or found.group() == text):
            return whole_sentences(text, *found.span())
    return None


# Dates

# The first three letters give the month, so the order here matters.
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
MONTH = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
DAY = r"\b(?P<day>\d{1,2})(?:st|nd|rd|th)?"
YEAR = r"(?P<year>(?:19|20)\d{2})\b"

# Tried in this order. Each date is taken out once found, so no part of it is read twice.
DATE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"{DAY}\s+(?:of\s+)?{MONTH}(?:,?\s+{YEAR})?",
        rf"\b{MONTH}\s+{DAY}\b(?!,\d)(?:,?\s+{YEAR})?",
        rf"\b{MONTH},?\s+{YEAR}",
        r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})\b",
        r"\b(?P<day>\d{1,2})[/.](?P<month>\d{1,2})[/.](?P<year>\d{4}|\d{2})\b",
        # A financial year, such as 2025/26, and then a year by itself.
        r"\b(?P<year>(?:19|20)\d{2})[/-](?P<end>\d{2})\b",
        rf"(?<![\d,.£]){YEAR}(?![,.]?\d)",
    )
]

# ("day", 3, 4) is 3 April, ("month", 4, 2022) is April 2022 and ("year", 0, 2022) is 2022.
DatePart = tuple[str, int, int]


def split_dates(text: str) -> tuple[set[DatePart], str]:
    """Return the parts of every date in a text, and the text without them.

    It reads dates with digits and full or short month names, such as 3 April 2022, Sept 9th,
    04/04/2022, 2022-04-04 and 2025/26. It does not see dates in words, such as "the fourth
    of May", or a year cut short, such as "spring '31".
    """
    parts: set[DatePart] = set()

    def take(found: re.Match[str]) -> str:
        """Note one date, and leave a gap where it was."""
        date = found.groupdict()
        name = date.get("month")
        month = None
        if name:
            month = int(name) if name.isdigit() else MONTHS.index(name[:3].lower()) + 1
        if month and date.get("day"):
            parts.add(("day", int(date["day"]), month))
        if date.get("year"):
            year = int(date["year"]) + (2000 if len(date["year"]) == 2 else 0)
            parts.add(("year", 0, year))
            if month:
                parts.add(("month", month, year))
            if date.get("end"):
                parts.add(("year", 0, year // 100 * 100 + int(date["end"])))
        return " | "

    for pattern in DATE_PATTERNS:
        text = pattern.sub(take, text)
    return parts, text


# Figures

SMALL_NUMBERS = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen"
)
TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
NUMBER_WORDS = {word: value for value, word in enumerate(SMALL_NUMBERS.split(), start=1)}
NUMBER_WORDS |= {word: value for value, word in zip(range(20, 100, 10), TENS.split(), strict=True)}
SCALES = {
    "k": 1_000,
    "m": 1_000_000,
    "bn": 1_000_000_000,
    "hundred": 100,
    "thousand": 1_000,
    "million": 1_000_000,
    "billion": 1_000_000_000,
}
WORD = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
FIGURE = re.compile(
    rf"(?P<pounds>£\s*)?(?:(?<![\w.,])|(?<=£)|(?<=£\s))"
    rf"(?:(?P<digits>\d+(?:,\d{{3}})*(?:\.\d+)?)|(?P<word>(?:{WORD})(?:-(?:{WORD}))?)\b)"
    r"(?:\s*(?P<scale>hundred|thousand|million|billion|bn|k|m)\b)?"
    r"(?P<percent>\s*%|\s+per\s?cent\b)?",
    re.IGNORECASE,
)

# The kind is "£", "%" or empty.
Figure = tuple[str, Decimal]


def figures_in(text: str) -> set[Figure]:
    """Return every number in a text, however it is written.

    £1.2m, £1.2 million and £1,200,000 are the same figure, and so are 3 and three. A sum of
    money or a percentage is also listed as a plain number, but a plain number is not listed
    as either. So "15" can come from "£15", but "£15" cannot come from "15 homes".
    """
    figures: set[Figure] = set()
    for found in FIGURE.finditer(text):
        if found["digits"]:
            value = Decimal(found["digits"].replace(",", ""))
        else:
            value = Decimal(sum(NUMBER_WORDS[word] for word in found["word"].lower().split("-")))
        scale = (found["scale"] or "").lower()
        # Without a pound sign, "10m" is more likely to be a length than ten million.
        if scale and (scale != "m" or found["pounds"]):
            value *= SCALES[scale]
        figures.add(("", value))
        if found["pounds"]:
            figures.add(("£", value))
        if found["percent"]:
            figures.add(("%", value))
    return figures


# The whole check

ADDRESS = re.compile(
    r"https?:|www\.|\w@\w|\b[\w-]+\.(?:[a-z]{2,}/|(?:com|org|net|info|io|uk|gov)\b)",
    re.IGNORECASE,
)


def unsupported_detail(claim: str, source: str, meeting_date: str) -> str | None:
    """Return "date" or "figure" if a claim has one that is not in the source, or None.

    The date of the meeting itself always counts as being in the source.
    """
    claim_dates, claim_rest = split_dates(claim)
    source_dates, source_rest = split_dates(source)
    # Minutes often leave the year out, so a day and month may take the year of the meeting.
    year = int(meeting_date[:4])
    source_dates |= {("month", part[2], year) for part in source_dates if part[0] == "day"}
    source_dates |= split_dates(meeting_date)[0]
    if not claim_dates <= source_dates:
        return "date"
    # "One" is too common in ordinary wording, such as "one of the options", to be checked.
    if not figures_in(claim_rest) - {("", Decimal(1))} <= figures_in(source_rest):
        return "figure"
    return None


def find_problem(claim: str, record: Record) -> str | None:
    """Return why the wording of a claim cannot be trusted, or None if nothing was found."""
    if not claim.strip():
        return "it is empty"
    if ADDRESS.search(claim):
        return "it contains a web or email address"
    source = f"{record['item_title']}\n{record['minutes_text']}\n{record['decision_text']}"
    detail = unsupported_detail(claim, source, record["meeting_date"])
    return f"it contains a {detail} that is not in the minutes" if detail else None
