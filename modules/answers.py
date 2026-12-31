"""Write answers and meeting summaries from the saved minutes, and check them.

An AI model writes the claims. Ordinary code then decides what the reader sees:

- The model points to an agenda item by number. The council, date, title and link shown
  with it are copied from the saved record, never from the model.
- Every claim comes with a quote. The words shown beside the claim are the council's own,
  copied from the record at the place where the quote was found.
- modules/checks.py removes any claim that fails its checks, and explains their limits.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import openai
from openai.types.responses import Response

import config
from modules import checks
from modules.plain_text import visible_text
from modules.records import Record
from modules.search import item_text

PROMPTS_DIR = Path(__file__).parent.parent / "prompts"

# These keep the cost of one request small. The longest meeting saved so far is about
# 130,000 characters. A reply that reaches its limit is reported as an error, not shown.
MAX_CONTENT_CHARACTERS = 400_000
MAX_REPLY_TOKENS = 32_000
TIMEOUT_SECONDS = 300

# What OpenAI calls the ways an account can run out of money. Trying again does not help.
# Read on 29 December 2026: https://developers.openai.com/api/docs/guides/error-codes
SPENDING_CODES = {
    "credit_balance_exhausted",
    "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded",
    "api_key_spend_limit_exceeded",
    "organization_usage_limit_exceeded",
    "insufficient_quota",
}
UNREADABLE = "The AI model's reply could not be read. Please try again."

# A description of the form a reply has to follow, written as a JSON schema.
Schema = dict[str, Any]


def entry_schema(text_name: str) -> Schema:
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


ANSWER_SCHEMA: Schema = {
    "type": "object",
    "properties": {
        "answered": {"type": "boolean"},
        "claims": {"type": "array", "items": entry_schema("claim")},
    },
    "required": ["answered", "claims"],
    "additionalProperties": False,
}
MEETING_SCHEMA: Schema = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": entry_schema("summary")}},
    "required": ["items"],
    "additionalProperties": False,
}


class AnswerError(Exception):
    """The model gave nothing that can be used. The message is safe to show to a reader."""

    def detail(self) -> str:
        """Return the cause, for whoever runs the app. It never includes any of the key."""
        cause = self.__cause__
        if cause is None:
            return "no other error"
        # OpenAI repeats the last characters of a wrong key in these two messages.
        if isinstance(cause, (openai.AuthenticationError, openai.PermissionDeniedError)):
            return type(cause).__name__
        return repr(cause)


@dataclass
class Claim:
    """One point that passed the checks, with the evidence to show beside it."""

    text: str
    passage: str  # the council's own words, copied from the record
    record: Record
    # False if a date or figure in the text is elsewhere in the item, not in the passage.
    details_in_passage: bool = True


# What the model sent for a claim that was removed, and the reason. Kept for testing.
Removed = tuple[object, str]


@dataclass
class Answer:
    """The reply to a question. With no claims, the minutes sent do not answer it."""

    claims: list[Claim] = field(default_factory=list)
    removed: list[Removed] = field(default_factory=list)


@dataclass
class Summary:
    """The reply for a whole meeting."""

    claims: list[Claim]
    missing: list[Record]  # items the model gave no usable summary for
    removed: list[Removed]


class LanguageModel(Protocol):
    """Anything that can be asked for a reply: the real model, or a stand-in for tests."""

    input_tokens: int
    output_tokens: int
    reply_limit: int  # the most tokens that one reply may use
    replied_as: str  # the exact version that sent the last reply, or empty before the first

    def ask(self, instructions: str, content: dict[str, Any], schema: Schema) -> object:
        """Return the reply, which should follow the schema but is not trusted to."""


# Asking the model


def has_key() -> bool:
    """Return True if a key has been set up, so that a model can be asked."""
    return config.OPENAI_API_KEY not in ("", "your_key_here")


def explain(code: str | None, kind: str | None = None) -> str:
    """Turn an error from OpenAI into a message for the reader."""
    if code in SPENDING_CODES or kind in SPENDING_CODES:
        return (
            "Written answers are paused because the spending limit has been reached. "
            "You can still search and read the minutes."
        )
    return "The AI model returned an error. Please try again later."


def write_message(content: dict[str, Any]) -> str:
    """Return the content as JSON, or raise AnswerError if it is too long to send."""
    message = json.dumps(content, ensure_ascii=False)
    if len(message) > MAX_CONTENT_CHARACTERS:
        raise AnswerError("These minutes are too long to send to the AI model.")
    return message


class Model:
    """Sends requests to the AI model and counts the tokens used."""

    def __init__(
        self,
        name: str | None = None,
        client: openai.OpenAI | None = None,
        reply_limit: int = MAX_REPLY_TOKENS,
    ) -> None:
        self.reply_limit = reply_limit
        self.name = name or config.LLM_MODEL
        # A request that ran out of time may still be charged for, so it is not sent again.
        self.client = client or openai.OpenAI(
            api_key=config.OPENAI_API_KEY, timeout=TIMEOUT_SECONDS, max_retries=0
        )
        self.input_tokens = 0
        self.output_tokens = 0
        self.replied_as = ""

    def ask(self, instructions: str, content: dict[str, Any], schema: Schema) -> object:
        """Return the model's reply, read from JSON.

        The instructions and the minutes travel separately. The minutes are sent as JSON,
        so nothing written in them can look like the end of the content. The model is given
        no tools, so all it can do is return text. With store set to False, OpenAI does not
        save the reply for later use, though it can keep safety logs for up to 30 days.
        """
        message = write_message(content)
        try:
            reply = self.client.responses.create(
                model=self.name,
                instructions=instructions,
                input=message,
                max_output_tokens=self.reply_limit,
                reasoning={"effort": "medium"},
                store=False,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "reply",
                        "strict": True,
                        "schema": schema,
                    }
                },
            )
        except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
            raise AnswerError("The AI model did not accept the key in the .env file.") from error
        except openai.APIConnectionError as error:
            raise AnswerError("The AI model could not be reached. Please try again.") from error
        except openai.APIError as error:
            reason = explain(error.code, error.type)
            if isinstance(error, openai.RateLimitError) and reason == explain(None):
                reason = "The AI model is busy. Please try again in a minute."
            raise AnswerError(reason) from error

        self.replied_as = reply.model
        if reply.usage:
            self.input_tokens += reply.usage.input_tokens
            self.output_tokens += reply.usage.output_tokens
        return read_reply(reply)


def read_reply(reply: Response) -> object:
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


def read_prompt(name: str) -> str:
    """Return the instructions for the model from a file in prompts/."""
    return (PROMPTS_DIR / name).read_text(encoding="utf-8")


def describe_items(numbered: dict[int, Record]) -> list[dict[str, Any]]:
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


def check_entry(
    entry: object, text_name: str, numbered: dict[int, Record]
) -> tuple[int, Claim] | str:
    """Return the item number and the claim, or the reason why the claim was removed."""
    if not isinstance(entry, dict):
        return "it is not in the right form"
    number, quote, text = entry.get("item"), entry.get("quote"), entry.get(text_name)
    # Python counts True and 1.0 as equal to 1, so the type is checked exactly.
    if type(number) is not int or not isinstance(quote, str) or not isinstance(text, str):
        return "it is not in the right form"
    record = numbered.get(number)
    if record is None:
        return "it points to an item that was not sent"
    # The minutes were cleaned in the same way when they were collected.
    quote, text = visible_text(quote), visible_text(text)
    passage = checks.find_passage(quote, record)
    if passage is None:
        return "its quote is not in the minutes, or is too short or too long"
    problem = checks.find_problem(text, record)
    if problem:
        return problem
    beside = checks.unsupported_detail(text, passage, record["meeting_date"]) is None
    return number, Claim(text.strip(), passage, record, beside)


def entries_in(reply: object, name: str) -> list[object]:
    """Return the list of claims or summaries in a reply. A reply without one is an error."""
    entries = reply.get(name) if isinstance(reply, dict) else None
    if not isinstance(entries, list):
        raise AnswerError(UNREADABLE)
    return entries


# The two modes


def answer_question(question: str, records: list[Record], model: LanguageModel) -> Answer:
    """Answer a question from the agenda items that the search found."""
    if not records:
        return Answer()
    numbered = dict(enumerate(records, start=1))
    reply = model.ask(
        read_prompt("answer_prompt.txt"),
        {"question": question, "agenda_items": describe_items(numbered)},
        ANSWER_SCHEMA,
    )
    entries = entries_in(reply, "claims")
    answered = reply.get("answered") if isinstance(reply, dict) else None
    if answered is False:
        return Answer()
    if answered is not True or not entries:
        raise AnswerError(UNREADABLE)

    answer = Answer()
    for entry in entries:
        result = check_entry(entry, "claim", numbered)
        if isinstance(result, str):
            answer.removed.append((entry, result))
        else:
            answer.claims.append(result[1])
    return answer


def summarise_meeting(records: list[Record], model: LanguageModel) -> Summary:
    """Summarise every agenda item of one meeting.

    The whole meeting is sent at once, with nothing cut off. Items that come back without a
    usable summary are sent once more. Any still without one are listed as missing.
    """
    numbered = dict(enumerate(records, start=1))
    found: dict[int, Claim] = {}
    removed: list[Removed] = []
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
            result = check_entry(entry, "summary", waiting)
            if isinstance(result, str):
                removed.append((entry, result))
            else:
                found.setdefault(*result)
        waiting = {number: record for number, record in numbered.items() if number not in found}
    return Summary(
        claims=[found[number] for number in sorted(found)],
        missing=list(waiting.values()),
        removed=removed,
    )
