"""Score the search alone. It costs nothing and sends nothing anywhere.

Each question with an answer is searched by word, by meaning, and by both together as the
app does it. A fact counts as found if any item that states it is in the first ten.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from modules.search import SearchIndex
from scoring.questions import KINDS, Question
from scoring.ranges import with_range

RESULTS = 10
METHODS = ("word", "meaning", "both")
ALL, SOME, NONE = "all of it", "part of it", "none of it"


@dataclass(frozen=True)
class SearchScore:
    """How well one search found the evidence for one question."""

    question: Question
    method: str
    found: str
    first_place: int | None  # the place of the first item that helps, from 1
    latest_found: bool | None  # None unless a later meeting changed the decision


def how_much_found(question: Question, items: Iterable[int]) -> str:
    """Say whether these items hold every fact a right answer needs, some, or none."""
    shown = set(items)
    found = sum(not shown.isdisjoint(fact.items) for fact in question.facts)
    if found == len(question.facts):
        return ALL
    return SOME if found else NONE


def search_by(method: str, index: SearchIndex, question: str) -> list[int]:
    """Return the council's numbers for the first ten items, best first."""
    if method == "both":
        return [record["item_id"] for record in index.search(question, limit=RESULTS)]
    search = index.search_words if method == "word" else index.search_meaning
    return [index.get_item(number)["item_id"] for number in search(question, {})[:RESULTS]]


def score(question: Question, method: str, items: list[int]) -> SearchScore:
    """Score one list of results."""
    helpful = set(question.items())
    places = [place for place, item in enumerate(items, start=1) if item in helpful]
    return SearchScore(
        question=question,
        method=method,
        found=how_much_found(question, items),
        first_place=places[0] if places else None,
        latest_found=not set(items).isdisjoint(question.latest) if question.latest else None,
    )


def score_search(questions: Iterable[Question], index: SearchIndex) -> list[SearchScore]:
    """Score every question that has an answer, with each method."""
    return [
        score(question, method, search_by(method, index, question.question))
        for question in questions
        if question.facts
        for method in METHODS
    ]


def describe(scores: list[SearchScore]) -> list[str]:
    """Return the scores as lines to print: totals first, then every question."""
    lines = ["How much of the evidence was in the first ten results:"]
    for method in METHODS:
        for kind in (None, *KINDS):
            chosen = [s for s in scores if s.method == method and kind in (None, s.question.kind)]
            if chosen:
                counts = Counter(s.found for s in chosen)
                parts = ", ".join(f"{found} {counts[found]}" for found in (SOME, NONE))
                score = with_range(counts[ALL], len(chosen))
                lines.append(f"  {method}, {kind or 'every kind'}: {ALL} {score}, {parts}")
    lines.append("Each question:")
    for s in scores:
        place = f"first at {s.first_place}" if s.first_place else "never"
        late = "" if s.latest_found is not False else ", current position missed"
        lines.append(f"  {s.question.number}, {s.method}: {s.found}, {place}{late}")
    return lines
