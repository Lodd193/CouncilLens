"""Read the test questions, and check them against the saved minutes.

questions.json holds no council text. The facts are in our own words, with the council's
number for each agenda item that states them. The questions are written and checked before
the search is tuned, so until their status is "fixed" nothing can be scored.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modules.records import Record
from modules.search import SearchIndex

QUESTIONS_FILE = Path(__file__).parent / "questions.json"
FIXED = "fixed"
NO_ANSWER = "no answer"
KINDS = ("one item", "several meetings", "later change", NO_ANSWER)


@dataclass(frozen=True)
class Fact:
    """Something a right answer has to say. Any one of the items is enough to show it."""

    fact: str
    items: tuple[int, ...]


@dataclass(frozen=True)
class Question:
    """A test question. It has no facts if the minutes hold no answer."""

    number: int
    kind: str
    councils: tuple[str, ...]
    question: str
    facts: tuple[Fact, ...]
    latest: tuple[int, ...]  # where a decision changed: the items with the current position
    note: str

    def items(self) -> list[int]:
        """Return every item that supports a fact, without repeats."""
        return list(dict.fromkeys(item for fact in self.facts for item in fact.items))


@dataclass(frozen=True)
class QuestionSet:
    """The questions, whether they are fixed, and a fingerprint that changes if they do."""

    status: str
    questions: tuple[Question, ...]
    fingerprint: str


def fingerprint(value: object) -> str:
    """Return a short code that changes if any part of the value changes."""
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_question(entry: Mapping[str, Any]) -> Question:
    """Turn one entry of the file into a question, or say what is wrong with it."""
    question = Question(
        number=entry["number"],
        kind=entry["kind"],
        councils=tuple(entry["councils"]),
        question=entry["question"],
        facts=tuple(Fact(fact["fact"], tuple(fact["items"])) for fact in entry["facts"]),
        latest=tuple(entry.get("latest", ())),
        note=entry.get("note", ""),
    )
    if question.kind not in KINDS:
        raise ValueError(f"question {question.number} has an unknown kind: {question.kind}")
    if bool(question.facts) == (question.kind == NO_ANSWER):
        raise ValueError(f"question {question.number} has the wrong facts for its kind")
    if not all(fact.items for fact in question.facts):
        raise ValueError(f"question {question.number} has a fact with no item")
    if not set(question.latest) <= set(question.items()):
        raise ValueError(f"question {question.number} has a latest item that supports no fact")
    return question


def load_questions(path: Path = QUESTIONS_FILE) -> QuestionSet:
    """Read the question file. The fingerprint covers the questions, not their status."""
    saved = json.loads(path.read_text(encoding="utf-8"))
    questions = tuple(read_question(entry) for entry in saved["questions"])
    if [question.number for question in questions] != list(range(1, len(questions) + 1)):
        raise ValueError("the questions are not numbered 1, 2, 3 and so on")
    return QuestionSet(saved["status"], questions, fingerprint(saved["questions"]))


def by_item_id(records: Iterable[Record]) -> dict[int, Record]:
    """Return the records by the council's number, which must not be used twice."""
    found: dict[int, Record] = {}
    for record in records:
        if record["item_id"] in found:
            raise ValueError(f"two saved agenda items have the number {record['item_id']}")
        found[record["item_id"]] = record
    return found


def indexed_records(index: SearchIndex) -> dict[int, Record]:
    """Return every record that the app can search, by the council's number."""
    return by_item_id(
        record
        for meeting in index.meetings()
        for record in index.meeting_items(
            meeting["council"], meeting["committee"], meeting["meeting_id"]
        )
    )


def check_items(questions: Iterable[Question], records: Mapping[int, Record]) -> list[str]:
    """Return a line for each item that is missing or belongs to another council."""
    problems = []
    for question in questions:
        for item in question.items():
            record = records.get(item)
            if record is None:
                problems.append(f"Question {question.number}: item {item} is not saved here")
            elif record["council"] not in question.councils:
                problems.append(f"Question {question.number}: item {item} is another council's")
    return problems


def minutes_fingerprint(records: Mapping[int, Record], items: Iterable[int] | None = None) -> str:
    """Return a code for the minutes, or for some items, whatever order they are saved in."""
    return fingerprint([records[item] for item in sorted(set(records if items is None else items))])
