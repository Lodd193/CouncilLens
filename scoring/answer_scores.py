"""Ask the test questions with a real model, and count what came back.

Each question is asked three times in the way the app does it. Questions with an answer are
asked once more with the right agenda items handed over, which shows what the model does
when the search is not to blame. Three whole meetings are summarised as well.

Code can tell when the app gave no answer. Whether an answer is right is marked by AI tools,
against facts written down beforehand, and the marks are read from a file. An answer to a question
that the minutes don't answer is always wrong, whatever its mark says.
"""

import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from functools import partial

from modules import answers
from modules.live_check import describe as describe_claims
from modules.records import Record
from modules.search import SearchIndex, item_text
from scoring.questions import KINDS, Question
from scoring.ranges import with_range
from scoring.results import Entry, SavedResults
from scoring.search_scores import ALL, RESULTS, how_much_found

RUNS = 3
SEARCHED, GIVEN, MEETING = "searched", "right items given", "whole meeting"

ERROR = "error"
RIGHT_SILENCE = "right to say there is no answer"
SEARCH_MISSED = "wrong 'no answer': the search missed evidence"
MODEL_MISSED = "wrong 'no answer': the model had the evidence"
ALL_REMOVED = "wrong 'no answer': the checks removed every point"
UNMARKED = "not marked yet"
MARKED_BY = "right and wrong were marked by AI tools, against facts written down beforehand"
WRONG = "wrong"
RIGHT = "right"
MARKS = (RIGHT, "incomplete", WRONG)
PROBLEMS = ("wrong_items", "wrong_names", "wrong_points")  # counted when marking
OUTCOMES = (
    *MARKS,
    RIGHT_SILENCE,
    SEARCH_MISSED,
    MODEL_MISSED,
    ALL_REMOVED,
    ERROR,
    UNMARKED,
)


# Asking


def ask_question(
    question: Question, setup: str, records: list[Record], model: answers.LanguageModel
) -> Entry:
    """Ask a question about these agenda items, and return what a reader would see."""
    answer = answers.answer_question(question.question, records, model)
    return {
        "question": question.number,
        "setup": setup,
        "items_sent": [record["item_id"] for record in records],
        **describe_claims(answer.claims, answer.removed),
    }


def ask_after_search(question: Question, index: SearchIndex, model: answers.LanguageModel) -> Entry:
    """Ask a question in the way the app does, using the agenda items its search finds."""
    records = index.search(question.question, limit=RESULTS)
    return ask_question(question, SEARCHED, records, model)


def choose_meetings(index: SearchIndex) -> list[list[Record]]:
    """Return the items of a short, a middling and the longest meeting, by words."""
    meetings = [
        index.meeting_items(meeting["council"], meeting["committee"], meeting["meeting_id"])
        for meeting in index.meetings()
    ]
    meetings.sort(key=lambda records: sum(len(item_text(record).split()) for record in records))
    return [meetings[len(meetings) // 10], meetings[len(meetings) // 2], meetings[-1]]


def summarise(records: list[Record], model: answers.LanguageModel) -> Entry:
    """Summarise a whole meeting, and return what a reader would see."""
    summary = answers.summarise_meeting(records, model)
    return {
        "setup": MEETING,
        "meeting": [records[0]["council"], records[0]["meeting_date"]],
        "items_sent": [record["item_id"] for record in records],
        "missing": [record["item_id"] for record in summary.missing],
        **describe_claims(summary.claims, summary.removed),
    }


def reply_names(question: Question, setup: str) -> list[str]:
    """Return the names that the replies to a question are saved under."""
    if setup == SEARCHED:
        return [f"question {question.number}, run {run}" for run in range(1, RUNS + 1)]
    return [f"question {question.number}, {GIVEN}"] if question.facts else []


def plan_requests(
    questions: Iterable[Question],
    index: SearchIndex,
    records: Mapping[int, Record],
    model: answers.LanguageModel,
) -> dict[str, Callable[[], Entry]]:
    """Return everything to ask, by name. Nothing is sent until each one is called."""
    requests: dict[str, Callable[[], Entry]] = {}
    for question in questions:
        for name in reply_names(question, SEARCHED):
            requests[name] = partial(ask_after_search, question, index, model)
        right_items = [records[item] for item in question.items()]
        for name in reply_names(question, GIVEN):
            requests[name] = partial(ask_question, question, GIVEN, right_items, model)
    for size, meeting in zip(("short", "middling", "longest"), choose_meetings(index), strict=True):
        requests[f"{size} meeting"] = partial(summarise, meeting, model)
    return requests


def run_requests(
    requests: Mapping[str, Callable[[], Entry]],
    results: SavedResults,
    model: answers.LanguageModel,
) -> None:
    """Make each request that has no saved result. A reply that can't be used is a result.

    If no reply comes, StopScoringError ends the run and nothing is saved for that request,
    so the next run asks it again.
    """
    for name, request in requests.items():
        if name in results.entries:
            continue
        before = model.input_tokens, model.output_tokens
        try:
            entry = request()
        except answers.AnswerError as error:
            entry = {"error": f"{error} ({error.detail()})"}
        entry["tokens"] = [model.input_tokens - before[0], model.output_tokens - before[1]]
        if model.input_tokens > before[0]:
            entry["model"] = model.replied_as
        results.add(name, entry)
        print(f"  {name}: {'error' if 'error' in entry else 'done'}")


# Counting


def check_marks(marks: Mapping[str, object], replies: Iterable[str]) -> None:
    """Stop if a mark can't be used, and say which reply it is for."""
    replies = set(replies)
    for name, mark in marks.items():
        if name not in replies:
            raise ValueError(f"there is a mark for {name}, but no saved reply has that name")
        if not isinstance(mark, dict) or mark.get("mark") not in MARKS:
            raise ValueError(
                f'the mark for {name} should look like {{"mark": "right"}}, using one of '
                f"{', '.join(MARKS)}, not {json.dumps(mark)}"
            )
        unknown = set(mark) - {"mark", *PROBLEMS}
        if unknown:
            raise ValueError(f"the mark for {name} has an unknown part: {', '.join(unknown)}")
        for problem in PROBLEMS:
            count = mark.get(problem, 0)
            if type(count) is not int or count < 0:
                raise ValueError(
                    f"the mark for {name} needs a whole number for {problem}, "
                    f"not {json.dumps(count)}"
                )


def outcome(question: Question, entry: Entry, mark: str | None) -> str:
    """Return what happened to a reader who asked this, as one of OUTCOMES."""
    if "error" in entry:
        return ERROR
    if entry["claims"]:
        if not question.facts:
            return WRONG
        if mark is None:
            return UNMARKED
        return mark
    if not question.facts:
        return RIGHT_SILENCE
    if entry["removed"]:
        return ALL_REMOVED
    return MODEL_MISSED if how_much_found(question, entry["items_sent"]) == ALL else SEARCH_MISSED


def find_outcomes(
    question: Question, setup: str, entries: Mapping[str, Entry], marks: Mapping[str, Entry]
) -> list[str]:
    """Return what happened in each reply to a question that has been saved."""
    return [
        outcome(question, entries[name], marks.get(name, {}).get("mark"))
        for name in reply_names(question, setup)
        if name in entries
    ]


def count_questions(
    questions: Iterable[Question],
    setup: str,
    entries: Mapping[str, Entry],
    marks: Mapping[str, Entry],
) -> list[str]:
    """Return how many questions the app got right, as lines to print.

    A question is right only if every run is right. The runs repeat the same question, so
    counting each one would make the likely range look narrower than it is.
    """
    rights: dict[str, list[bool]] = {"every kind": []}
    mixed, waiting = [], []
    for question in questions:
        expected = len(reply_names(question, setup))
        outcomes = find_outcomes(question, setup, entries, marks)
        if len(outcomes) < expected or UNMARKED in outcomes:
            waiting.append(str(question.number))
        elif outcomes:
            right = all(result in (RIGHT, RIGHT_SILENCE) for result in outcomes)
            for kind in ("every kind", question.kind):
                rights.setdefault(kind, []).append(right)
            if len(set(outcomes)) > 1:
                mixed.append(f"{question.number} ({', '.join(outcomes)})")
    if waiting:
        return [f"questions right, {setup}: not counted until finished: {', '.join(waiting)}"]
    lines = [
        f"questions right, {setup}, {kind}: {with_range(sum(right), len(right))}"
        for kind, right in rights.items()
    ]
    if mixed:
        lines.append(f"questions where the runs differ: {'; '.join(mixed)}")
    return lines


def describe(
    questions: Iterable[Question], entries: Mapping[str, Entry], marks: Mapping[str, Entry]
) -> list[str]:
    """Return the counts as lines to print. The kinds of mistake are never added together."""
    check_marks(marks, entries)
    questions = list(questions)
    lines = [MARKED_BY]
    for setup in (SEARCHED, GIVEN):
        lines.extend(count_questions(questions, setup, entries, marks))
    for setup in (SEARCHED, GIVEN):
        for kind in KINDS:
            counts = Counter(
                result
                for question in questions
                if question.kind == kind
                for result in find_outcomes(question, setup, entries, marks)
            )
            if counts:
                parts = ", ".join(f"{name} {counts[name]}" for name in OUTCOMES if counts[name])
                lines.append(f"replies, {setup}, {kind}: {parts}, of {counts.total()}")

    for name, entry in entries.items():
        if entry.get("setup") == MEETING:
            lines.append(
                f"{name}: {len(entry['claims'])} of {len(entry['items_sent'])} items summarised"
            )
        elif "meeting" in name and "error" in entry:
            lines.append(f"{name}: {ERROR}")

    for problem in PROBLEMS:
        total = sum(mark.get(problem, 0) for mark in marks.values())
        lines.append(f"{problem.replace('_', ' ')}, found when marking: {total}")
    reasons = Counter(
        removed["reason"] for entry in entries.values() for removed in entry.get("removed", ())
    )
    tokens_in, tokens_out = (
        sum(entry["tokens"][place] for entry in entries.values()) for place in (0, 1)
    )
    lines.append(f"tokens: {tokens_in:,} sent, {tokens_out:,} returned")
    lines.append(f"points removed by the checks: {reasons.total()}")
    lines.extend(f"  {count} because {reason}" for reason, count in reasons.most_common())
    waiting = [name for name, entry in entries.items() if entry.get("claims") and name not in marks]
    if waiting:
        lines.append(f"still to mark: {'; '.join(waiting)}")
    return lines
