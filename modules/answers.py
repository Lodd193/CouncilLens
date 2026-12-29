"""Write answers and meeting summaries from the saved minutes, and check them.

An AI model writes the words. Ordinary code then decides what the reader sees:

- The model points to an agenda item by number. The council, date, title and link shown
  with it are copied from the saved record, never from the model.
- Every claim comes with a quote, which has to appear in the item it points to.
- A claim that contains a link, or a date that is not in the record, is removed.

These checks show that the quoted words are in the minutes. They cannot show that the
words support the claim. That is tested separately, in step 6 of PLAN.md.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import openai

import config
from modules.search import item_text

PROMPTS_DIR = Path(__file__).parent.parent / "prompts"

# The longest reply allowed. A reply that reaches it is reported as an error, not shown.
MAX_REPLY_TOKENS = 32000
TIMEOUT_SECONDS = 300

# What OpenAI calls the ways an account can run out of money. Trying again does not help.
SPENDING_CODES = {
    "credit_balance_exhausted",
    "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded",
    "api_key_spend_limit_exceeded",
    "organization_usage_limit_exceeded",
    "insufficient_quota",
}
UNREADABLE = "The AI model's reply could not be read. Please try again."

# A quote shorter than this proves little, unless it is the whole of a very short item.
SHORTEST_QUOTE = 4


def entry_schema(text_name):
    """Describe one claim or summary, in the form the model has to follow."""
    return {
        "type": "object",
        "properties": {
            "item": {"type": "integer"},
            "quote": {"type": "string"},
            text_name: {"type": "string"},
        },
        "required": ["item", "quote", text_name],
        "additionalProperties": False,
    }


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answered": {"type": "boolean"},
        "claims": {"type": "array", "items": entry_schema("claim")},
    },
    "required": ["answered", "claims"],
    "additionalProperties": False,
}
MEETING_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": entry_schema("summary")}},
    "required": ["items"],
    "additionalProperties": False,
}


class AnswerError(Exception):
    """The model gave nothing that can be used. The message is safe to show to a reader."""


@dataclass
class Claim:
    text: str
    quote: str
    record: dict


@dataclass
class Answer:
    claims: list = field(default_factory=list)
    removed: list = field(default_factory=list)  # (the model's entry, the reason), for testing


@dataclass
class Summary:
    claims: list
    missing: list  # records the model gave no usable summary for
    removed: list


# Asking the model


def has_key():
    return config.OPENAI_API_KEY not in ("", "your_key_here")


def explain(code, kind=None):
    """Turn an error from OpenAI into a message for the reader."""
    if code in SPENDING_CODES or kind in SPENDING_CODES:
        return ("Written answers are paused because the spending limit has been reached. "
                "You can still search and read the minutes.")
    return "The AI model returned an error. Please try again later."


class Model:
    """Sends requests to the AI model and counts the tokens used."""

    def __init__(self, name=None, client=None):
        self.name = name or config.LLM_MODEL
        self.client = client or openai.OpenAI(
            api_key=config.OPENAI_API_KEY, timeout=TIMEOUT_SECONDS, max_retries=1
        )
        self.input_tokens = 0
        self.output_tokens = 0

    def ask(self, instructions, content, schema):
        """Return the model's reply as a dictionary that follows the schema.

        The instructions and the minutes travel separately. The minutes are sent as JSON,
        so nothing written in them can look like the end of the content. The model is given
        no tools, so all it can do is return text. With store set to False, OpenAI does not
        save the reply for later use, though it can keep safety logs for up to 30 days.
        """
        try:
            reply = self.client.responses.create(
                model=self.name,
                instructions=instructions,
                input=json.dumps(content, ensure_ascii=False),
                max_output_tokens=MAX_REPLY_TOKENS,
                reasoning={"effort": "medium"},
                store=False,
                text={
                    "format": {
                        "type": "json_schema", "name": "reply", "strict": True, "schema": schema
                    }
                },
            )
        except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
            raise AnswerError("The AI model did not accept the key in the .env file.") from error
        except openai.APIConnectionError as error:
            raise AnswerError("The AI model could not be reached. Please try again.") from error
        except openai.APIError as error:
            message = explain(error.code, error.type)
            if isinstance(error, openai.RateLimitError) and message == explain(None):
                message = "The AI model is busy. Please try again in a minute."
            raise AnswerError(message) from error

        if reply.usage:
            self.input_tokens += reply.usage.input_tokens
            self.output_tokens += reply.usage.output_tokens
        return read_reply(reply)


def read_reply(reply):
    """Return the contents of a finished reply. Never use part of an unfinished one."""
    if reply.status == "incomplete":
        raise AnswerError("The reply was cut off before the end, so it is not shown.")
    if reply.status != "completed":
        raise AnswerError(explain(reply.error.code if reply.error else None))
    parts = [part for item in reply.output if item.type == "message" for part in item.content]
    if any(part.type == "refusal" for part in parts):
        raise AnswerError("The AI model declined to answer this.")
    try:
        return json.loads(reply.output_text)
    except ValueError as error:
        raise AnswerError(UNREADABLE) from error


def read_prompt(name):
    return (PROMPTS_DIR / name).read_text(encoding="utf-8")


def describe_items(numbered):
    """Return the agenda items as the model sees them.

    The council and date are included so that the model can tell which council an item is
    about and which decision came later.
    """
    return [
        {
            "number": number,
            "council": record["council"],
            "committee": record["committee"],
            "meeting_date": record["meeting_date"],
            "title": record["item_title"],
            "minutes": item_text(record),
        }
        for number, record in numbered.items()
    ]


# Checking the reply


def plain(text):
    """Even out spacing, capitals and the style of quotation marks. Change nothing else."""
    for style, simple in (("‘", "'"), ("’", "'"), ("“", '"'), ("”", '"')):
        text = text.replace(style, simple)
    return " ".join(text.split()).casefold()


def quote_is_in(quote, text):
    """Return True if the quote appears in the text, word for word."""
    quote, text = plain(quote), plain(text)
    if not quote:
        return False
    if len(quote.split()) < SHORTEST_QUOTE and quote != text:
        return False
    # The quote must not start or stop partway through a word or a number such as 15,000.
    pattern = rf"(?<!\w)(?<!\d[.,]){re.escape(quote)}(?!\w)(?![.,]\d)"
    return re.search(pattern, text) is not None


MONTHS = (
    "january february march april may june july august september october november december"
).split()
MONTH = f"({'|'.join(MONTHS)})"


def dates_in(text):
    """Return the (day, month) pairs, (month, year) pairs and years written in the text."""
    text = text.casefold()
    days, months, years = set(), set(), set()

    def add(day, month, year):
        month = MONTHS.index(month) + 1 if month in MONTHS else int(month)
        if day:
            days.add((int(day), month))
        if year:
            year = int(year) + (2000 if len(year) == 2 else 0)
            months.add((month, year))
            years.add(year)

    for day, month, year in re.findall(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}\b(?:,?\s+(\d{{4}})\b)?", text
    ):
        add(day, month, year)
    for month, day, year in re.findall(
        rf"\b{MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}})\b)?", text
    ):
        add(day, month, year)
    for month, year in re.findall(rf"\b{MONTH},?\s+(\d{{4}})\b", text):
        add(None, month, year)
    for day, month, year in re.findall(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})\b", text):
        add(day, month, year)
    for year, month, day in re.findall(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        add(day, month, year)
    years.update(int(year) for year in re.findall(r"(?<![\d,£])((?:19|20)\d{2})(?![\d,])", text))
    return days, months, years


def dates_are_in(claim, record):
    """Return True if every date in the claim is in the item, or is the meeting's own date.

    Minutes often leave the year out, so a day and month may take the year of the meeting.
    """
    claim_days, claim_months, claim_years = dates_in(claim)
    days, months, years = dates_in(
        f"{record['item_title']}\n{item_text(record)}\n{record['meeting_date']}"
    )
    meeting_year = int(record["meeting_date"][:4])
    months |= {(month, meeting_year) for _, month in days}
    return claim_days <= days and claim_months <= months and claim_years <= years


def check_entry(entry, text_name, numbered):
    """Return (claim, None) if the entry passes every check, or (None, reason) if not."""
    try:
        text, quote, number = entry[text_name], entry["quote"], entry["item"]
        if not text.strip():
            return None, "it is empty"
        record = numbered.get(number)
        if record is None:
            return None, "it points to an item that was not sent"
        if not quote_is_in(quote, item_text(record)):
            return None, "its quote is not in the minutes"
    except (KeyError, TypeError, AttributeError):
        return None, "it is not in the right form"
    if re.search(r"https?:|www\.", text, re.IGNORECASE):
        return None, "it contains a link"
    if not dates_are_in(text, record):
        return None, "it contains a date that is not in the minutes"
    return Claim(text.strip(), " ".join(quote.split()), record), None


def entries_in(reply, name):
    entries = reply.get(name) if isinstance(reply, dict) else None
    if not isinstance(entries, list):
        raise AnswerError(UNREADABLE)
    return entries


# The two modes


def answer_question(question, records, model):
    """Answer a question from the agenda items that the search found.

    An answer with no claims means that these items do not answer the question.
    """
    if not records:
        return Answer()
    numbered = dict(enumerate(records, start=1))
    reply = model.ask(
        read_prompt("answer_prompt.txt"),
        {"question": question, "agenda_items": describe_items(numbered)},
        ANSWER_SCHEMA,
    )
    entries = entries_in(reply, "claims")
    answer = Answer()
    if reply.get("answered") is not True:
        return answer
    for entry in entries:
        claim, reason = check_entry(entry, "claim", numbered)
        if claim:
            answer.claims.append(claim)
        else:
            answer.removed.append((entry, reason))
    return answer


def summarise_meeting(records, model):
    """Summarise every agenda item of one meeting.

    The whole meeting is sent at once, with nothing cut off. Items that come back without a
    usable summary are sent once more. Any still without one are listed as missing.
    """
    numbered = dict(enumerate(records, start=1))
    found, removed = {}, []
    waiting = numbered
    for _ in range(2):
        if not waiting:
            break
        reply = model.ask(
            read_prompt("meeting_prompt.txt"),
            {"agenda_items": describe_items(waiting)},
            MEETING_SCHEMA,
        )
        for entry in entries_in(reply, "items"):
            claim, reason = check_entry(entry, "summary", waiting)
            if claim:
                found.setdefault(entry["item"], claim)
            else:
                removed.append((entry, reason))
        waiting = {number: record for number, record in numbered.items() if number not in found}
    return Summary(
        claims=[found[number] for number in sorted(found)],
        missing=list(waiting.values()),
        removed=removed,
    )
