"""Tests for the scoring of the search, the answers and the AI judge.

They use invented minutes, invented questions and stand-in replies, so they need no internet
or key and cost nothing. Only the first two tests read the real question file.
"""

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import openai
import pytest

import config
from modules import answers, live_check, search
from scoring import __main__ as command
from scoring import answer_scores, budget, judge, questions, results, seal, search_scores
from scoring.answer_scores import GIVEN, SEARCHED
from scoring.budget import LimitedModel, StopScoringError
from scoring.questions import Fact, Question, QuestionSet
from tests.helpers import make_record

LIBRARY = make_record(11, "Library", "The library will open on Saturdays from 3 April.")
LATER = make_record(12, "Library Hours", "The library will now open on Sundays.", day="2023-03-01")
PARK = make_record(13, "Park", "The park will close.", council="Wolverhampton", meeting_id=2)
RECORDS = {record["item_id"]: record for record in (LIBRARY, LATER, PARK)}

SENTENCE = "the library will open on saturdays"
GOOD_REPLY = {
    "answered": True,
    "claims": [{"item": 1, "quote": SENTENCE, "claim": "The library opens on Saturdays."}],
}
NO_REPLY = {"answered": False, "claims": []}


def make_question(
    number: int = 1,
    kind: str = "later change",
    facts: tuple[tuple[int, ...], ...] = ((11, 12), (12,)),
    latest: tuple[int, ...] = (12,),
) -> Question:
    """Return an invented question. Each group of item numbers supports one fact."""
    return Question(
        number=number,
        kind=kind,
        councils=("Sandwell",),
        question="When does the library open?",
        facts=tuple(Fact("A fact.", items) for items in facts),
        latest=latest,
        note="",
    )


ANSWERED = make_question()
UNANSWERED = make_question(2, "no answer", (), ())


class StandIn:
    """Takes the place of the model. Gives set replies, and uses the same tokens each time."""

    def __init__(self, *replies: object, tokens: tuple[int, int] = (1000, 100)) -> None:
        self.replies = list(replies)
        self.tokens = tokens
        self.sent: list[dict[str, Any]] = []
        self.input_tokens = self.output_tokens = 0

    def ask(self, instructions: str, content: dict[str, Any], schema: answers.Schema) -> object:
        """Return the next set reply, or raise it if it is an error."""
        self.sent.append(content)
        reply = self.replies.pop(0)
        self.input_tokens += self.tokens[0]
        self.output_tokens += self.tokens[1]
        if isinstance(reply, Exception):
            raise reply
        return reply


def api_error(status: int | None) -> answers.AnswerError:
    """Return the error the app raises when OpenAI sends this status, or never replies."""
    request = httpx2.Request("POST", "https://example.org")
    error = answers.AnswerError("It did not work.")
    if status is None:
        error.__cause__ = openai.APITimeoutError(request)
    else:
        response = httpx2.Response(status, request=request)
        error.__cause__ = openai.APIStatusError("No.", response=response, body=None)
    return error


# The question file


def test_real_questions_follow_the_plan() -> None:
    saved = questions.load_questions()
    kinds = Counter(question.kind for question in saved.questions)
    assert kinds == {"one item": 9, "several meetings": 5, "later change": 5, "no answer": 5}
    councils = Counter(council for question in saved.questions for council in question.councils)
    assert councils == {"Sandwell": 13, "Wolverhampton": 12}
    for question in saved.questions:
        assert bool(question.latest) == (question.kind == "later change")
        if question.kind in ("several meetings", "later change"):
            assert len(question.facts) > 1


def test_real_questions_are_not_the_practice_questions() -> None:
    practice = {question for question, _ in live_check.QUESTIONS}
    assert practice.isdisjoint(q.question for q in questions.load_questions().questions)


def question_entry(**changes: object) -> dict[str, object]:
    """Return a question as it is written in the file. As it stands, it is allowed."""
    entry: dict[str, object] = {
        "number": 1,
        "kind": "one item",
        "councils": ["Sandwell"],
        "question": "When does the library open?",
        "facts": [{"fact": "On Saturdays.", "items": [11]}],
    }
    return {**entry, **changes}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"kind": "other"}, "unknown kind"),
        ({"facts": []}, "wrong facts"),
        ({"kind": "no answer"}, "wrong facts"),
        ({"facts": [{"fact": "On Saturdays.", "items": []}]}, "no item"),
        ({"latest": [99]}, "supports no fact"),
        ({"number": 2}, "not numbered"),
    ],
)
def test_mistake_in_the_question_file_is_reported(
    tmp_path: Path, changes: dict[str, object], message: str
) -> None:
    path = tmp_path / "questions.json"
    path.write_text(json.dumps({"status": "draft", "questions": [question_entry(**changes)]}))
    with pytest.raises(ValueError, match=message):
        questions.load_questions(path)


def test_fingerprint_changes_with_the_questions_but_not_when_they_are_fixed(tmp_path: Path) -> None:
    def code(status: str, **changes: object) -> str:
        path = tmp_path / "questions.json"
        path.write_text(json.dumps({"status": status, "questions": [question_entry(**changes)]}))
        return questions.load_questions(path).fingerprint

    assert code("draft") == code("fixed") != code("fixed", question="When does it shut?")


def test_minutes_fingerprint_depends_on_the_text_and_not_the_order() -> None:
    backwards = dict(reversed(RECORDS.items()))
    changed = {**RECORDS, 13: make_record(13, "Park", "The park will open.")}
    whole = questions.minutes_fingerprint(RECORDS)
    assert questions.minutes_fingerprint(backwards) == whole
    assert questions.minutes_fingerprint(changed) != whole
    cited = questions.minutes_fingerprint(RECORDS, [12, 11, 11])
    assert questions.minutes_fingerprint(changed, [11, 12]) == cited != whole


def test_missing_items_and_other_councils_items_are_reported() -> None:
    question = make_question(facts=((11, 13), (99,)), latest=())
    assert questions.check_items([question], RECORDS) == [
        "Question 1: item 13 is another council's",
        "Question 1: item 99 is not saved here",
    ]


def test_item_number_used_twice_is_refused() -> None:
    with pytest.raises(ValueError, match="number 11"):
        questions.by_item_id([LIBRARY, LIBRARY])


# Scoring the search


@pytest.mark.parametrize(
    ("items", "found", "place", "latest"),
    [
        ([12, 11], "all of it", 1, True),
        ([13, 12], "all of it", 2, True),
        ([13, 99, 11], "part of it", 3, False),
        ([13], "none of it", None, False),
        ([], "none of it", None, False),
    ],
)
def test_search_score(items: list[int], found: str, place: int | None, latest: bool) -> None:
    score = search_scores.score(ANSWERED, "word", items)
    assert (score.found, score.first_place, score.latest_found) == (found, place, latest)


def test_latest_item_is_only_scored_where_a_decision_changed() -> None:
    question = make_question(kind="one item", facts=((11,),), latest=())
    assert search_scores.score(question, "word", [13]).latest_found is None


def test_search_report_counts_each_method_and_kind() -> None:
    single = make_question(3, "one item", ((11,),), ())
    scores = [
        search_scores.score(ANSWERED, "word", [11]),
        search_scores.score(single, "word", [11]),
        search_scores.score(single, "both", [13]),
    ]
    lines = "\n".join(search_scores.describe(scores))
    assert "word, every kind: all of it 1, part of it 1, none of it 0, of 2" in lines
    assert "word, one item: all of it 1, part of it 0, none of it 0, of 1" in lines
    assert "both, every kind: all of it 0, part of it 0, none of it 1, of 1" in lines
    assert "1, word: part of it, first at 1, current position missed" in lines


# The spending limit


def limited(tmp_path: Path, stand_in: StandIn, limit: float = 1.60) -> LimitedModel:
    """Return a stand-in with the spending limit around it, at gpt-6-luna's price."""
    return LimitedModel("gpt-6-luna", stand_in, tmp_path / "spending.json", limit)


def test_real_cost_is_added_up_across_runs(tmp_path: Path) -> None:
    for _ in range(2):
        model = limited(tmp_path, StandIn("a", "b", tokens=(1_000_000, 100_000)))
        model.ask("", {}, {})
        model.ask("", {}, {})
        assert (model.input_tokens, model.output_tokens) == (2_000_000, 200_000)
    # Each request is a million tokens in at $0.10 and a tenth of a million out at $0.50.
    assert budget.read_spending(tmp_path / "spending.json") == pytest.approx(4 * 0.15)


def test_request_that_could_pass_the_limit_is_not_sent(tmp_path: Path) -> None:
    most = budget.cost("gpt-6-luna", len("{}{}") + budget.EXTRA_TOKENS, answers.MAX_REPLY_TOKENS)
    refused, allowed = StandIn("a"), StandIn("a")
    with pytest.raises(StopScoringError, match="would pass the limit"):
        limited(tmp_path, refused, most * 0.999).ask("", {}, {})
    assert refused.sent == [] and budget.read_spending(tmp_path / "spending.json") == 0
    limited(tmp_path, allowed, most * 1.001).ask("", {}, {})
    assert len(allowed.sent) == 1


def test_long_minutes_count_towards_the_limit(tmp_path: Path) -> None:
    model = limited(tmp_path, StandIn("a"), 0.03)
    with pytest.raises(StopScoringError):
        model.ask("", {"minutes": "é" * 100_000}, {})


@pytest.mark.parametrize("status", [None, 500])
def test_request_that_may_have_been_charged_for_counts_in_full(
    tmp_path: Path, status: int | None
) -> None:
    with pytest.raises(answers.AnswerError):
        limited(tmp_path, StandIn(api_error(status), tokens=(0, 0))).ask("", {}, {})
    assert budget.read_spending(tmp_path / "spending.json") > 0.016


@pytest.mark.parametrize("status", [401, 429])
def test_request_that_openai_refused_costs_nothing_and_stops_the_run(
    tmp_path: Path, status: int
) -> None:
    with pytest.raises(StopScoringError, match="did not work"):
        limited(tmp_path, StandIn(api_error(status), tokens=(0, 0))).ask("", {}, {})
    assert budget.read_spending(tmp_path / "spending.json") == 0


def test_model_with_no_known_price_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="price of other"):
        LimitedModel("other", StandIn(), tmp_path / "spending.json")


# Asking the questions


def test_run_keeps_errors_carries_on_and_can_be_continued(tmp_path: Path) -> None:
    path = tmp_path / "answers.json"
    model = StandIn("first", answers.AnswerError("Cut off."), StopScoringError("Enough."))
    requests = {name: lambda: {"reply": model.ask("", {}, {})} for name in "abcd"}
    with pytest.raises(StopScoringError):
        answer_scores.run_requests(requests, results.SavedResults(path, {}), model)

    saved = results.SavedResults(path, {})
    assert list(saved.entries) == ["a", "b"]
    assert saved.entries["a"] == {"reply": "first", "tokens": [1000, 100]}
    assert "Cut off." in saved.entries["b"]["error"]

    model.replies = ["third", "fourth"]
    answer_scores.run_requests(requests, saved, model)
    assert [entry.get("reply") for entry in saved.entries.values()] == [
        "first",
        None,
        "third",
        "fourth",
    ]


def test_meetings_are_chosen_by_their_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search, "make_embedder", lambda: lambda texts: [[1.0]] * len(texts))
    folder = tmp_path / "data" / "sandwell" / "cabinet"
    folder.mkdir(parents=True)
    for number, words in ((1, 30), (2, 10), (3, 20)):
        record = make_record(number, "Item", "word " * words, meeting_id=number)
        (folder / f"{number}.json").write_text(json.dumps([record]))
    search.build_index(tmp_path / "data", tmp_path / "index")
    index = search.SearchIndex(tmp_path / "index")
    chosen = answer_scores.choose_meetings(index)
    index.close()
    assert [records[0]["meeting_id"] for records in chosen] == [2, 3, 1]


def test_results_made_with_different_settings_are_not_mixed(tmp_path: Path) -> None:
    path = tmp_path / "answers.json"
    results.SavedResults(path, {"model": "a", "minutes": "1"}).add("x", {})
    with pytest.raises(ValueError, match="different minutes"):
        results.SavedResults(path, {"model": "a", "minutes": "2"})


def entry(claims: int = 0, removed: int = 0, sent: tuple[int, ...] = (11, 12)) -> results.Entry:
    """Return a saved answer with this many points shown and removed."""
    gone = [{"entry": {}, "reason": "its quote is not in the minutes"}] * removed
    return {"claims": [{}] * claims, "removed": gone, "items_sent": list(sent)}


@pytest.mark.parametrize(
    ("question", "saved", "mark", "expected"),
    [
        (ANSWERED, entry(claims=1), "incomplete", "incomplete"),
        (ANSWERED, entry(claims=1), None, "not marked yet"),
        (ANSWERED, entry(), None, answer_scores.MODEL_MISSED),
        (ANSWERED, entry(sent=(11,)), None, answer_scores.SEARCH_MISSED),
        (ANSWERED, entry(removed=1), None, answer_scores.ALL_REMOVED),
        (ANSWERED, {"error": "Cut off."}, None, "error"),
        (UNANSWERED, entry(), None, answer_scores.RIGHT_SILENCE),
        (UNANSWERED, entry(claims=1), "wrong", "wrong"),
    ],
)
def test_outcome(question: Question, saved: results.Entry, mark: str | None, expected: str) -> None:
    assert answer_scores.outcome(question, saved, mark) == expected


def test_unknown_mark_is_refused() -> None:
    with pytest.raises(ValueError, match="not fine"):
        answer_scores.outcome(ANSWERED, entry(claims=1), "fine")


def test_answer_report_keeps_the_kinds_of_mistake_apart() -> None:
    entries = {
        "question 1, run 1": entry(claims=1, removed=1),
        "question 1, run 2": entry(),
        "question 1, right items given": entry(claims=1),
        "question 2, run 1": entry(claims=2),
        "short meeting": {**entry(claims=1), "setup": "whole meeting"},
        "longest meeting": {"error": "Cut off."},
    }
    marks = {
        "question 1, run 1": {"mark": "right", "wrong_items": 2},
        "question 2, run 1": {"mark": "wrong", "wrong_names": 1},
    }
    lines = answer_scores.describe([ANSWERED, UNANSWERED], entries, marks)
    assert lines == [
        f"{SEARCHED}, later change: right 1, {answer_scores.MODEL_MISSED} 1, of 2",
        f"{SEARCHED}, no answer: wrong 1, of 1",
        f"{GIVEN}, later change: not marked yet 1, of 1",
        "short meeting: 1 of 2 items summarised",
        "longest meeting: error",
        "wrong items, marked by hand: 2",
        "wrong names, marked by hand: 1",
        "wrong points, marked by hand: 0",
        "points removed by the checks: 1",
        "  1 because its quote is not in the minutes",
        "still to mark by hand: question 1, right items given; short meeting",
    ]


# The judge

CLAIM = "The library will open on Saturdays."


def test_judge_sees_the_claim_and_the_whole_item() -> None:
    model = StandIn({"verdict": "no", "reason": "Wrong day."})
    assert judge.judge_claim(CLAIM, LIBRARY, model) == {"verdict": "no", "reason": "Wrong day."}
    assert model.sent == [
        {
            "claim": CLAIM,
            "agenda_item": {
                "council": "Sandwell",
                "committee": "Cabinet",
                "meeting_date": "2022-06-22",
                "title": "Library",
                "minutes": LIBRARY["minutes_text"],
            },
        }
    ]


@pytest.mark.parametrize("reply", [{"verdict": "maybe", "reason": ""}, {}, None, "yes"])
def test_unreadable_verdict_is_an_error(reply: object) -> None:
    with pytest.raises(answers.AnswerError):
        judge.judge_claim(CLAIM, LIBRARY, StandIn(reply))


def verdicts(caught: int, wrong: int, passed: int, good: int) -> judge.Comparison:
    """Compare a judge that got this many of the wrong and good claims right."""
    marks = {f"w{n}": "no" for n in range(wrong)} | {f"g{n}": "yes" for n in range(good)}
    said = {f"w{n}": "no" if n < caught else "yes" for n in range(wrong)}
    said |= {f"g{n}": "yes" if n < passed else "no" for n in range(good)}
    return judge.compare({name: {"verdict": verdict} for name, verdict in said.items()}, marks)


@pytest.mark.parametrize(
    ("comparison", "expected"),
    [
        (verdicts(8, 10, 9, 10), True),
        (verdicts(7, 10, 10, 10), False),
        (verdicts(10, 10, 8, 10), False),
        (verdicts(0, 0, 10, 10), None),
        (verdicts(10, 10, 0, 0), None),
    ],
)
def test_judge_has_to_reach_both_targets(
    comparison: judge.Comparison, expected: bool | None
) -> None:
    assert comparison.good_enough() is expected


def test_not_sure_and_errors_never_count_as_a_success() -> None:
    marks = {"a": "no", "b": "yes", "c": "no", "d": "yes", "e": "not sure"}
    said: dict[str, results.Entry] = {
        "a": {"verdict": "not sure"},
        "b": {"verdict": "not sure"},
        "c": {"error": "Cut off."},
        "d": {"error": "Cut off."},
        "e": {"verdict": "yes"},
    }
    assert judge.compare(said, marks) == judge.Comparison(
        wrong=2, caught=0, good=2, passed=0, unsure=2, errors=2
    )


def test_real_and_changed_claims_are_counted_apart() -> None:
    marks = {"a": "yes", "b": "no", "c": "no", "d": "yes", "e": "no"}
    said: dict[str, results.Entry] = {name: {"verdict": "no"} for name in marks}
    said["a"]["verdict"] = said["b"]["verdict"] = "yes"
    lines = judge.describe(said, marks, {"c", "d", "e"})
    assert "all claims: caught 2 of 3 wrong claims, passed 1 of 2 good claims" in lines[0]
    assert "real claims: caught 0 of 1 wrong claims, passed 1 of 1 good claims" in lines[1]
    assert "changed claims: caught 2 of 2 wrong claims, passed 0 of 1 good claims" in lines[2]
    assert lines[3] == "changed claims that were not marked wrong by hand: 1"


@pytest.mark.parametrize(
    ("said", "marks", "changed", "message"),
    [
        ({"a": {"verdict": "yes"}}, {"a": "fine"}, set(), "not fine"),
        ({"a": {"verdict": "yes"}}, {"a": "yes", "b": "no"}, set(), "not the claims"),
        ({"a": {"verdict": "yes"}}, {"a": "yes"}, {"z"}, "was not marked"),
    ],
)
def test_marks_that_do_not_fit_are_refused(
    said: dict[str, results.Entry], marks: dict[str, str], changed: set[str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        judge.describe(said, marks, changed)


# The sealed record


def test_sealed_record_can_be_checked_and_cannot_be_altered(tmp_path: Path) -> None:
    path = tmp_path / "record.json"
    path.write_text(json.dumps({"changed": {"a": "The first wording."}}))
    code = seal.seal(path, tmp_path / "project")
    assert len(json.loads(path.read_text())[seal.CODE]) == 64
    assert seal.seal(path, tmp_path / "project") == code
    assert seal.open_record(path, code) == {"a"}

    path.write_text(path.read_text().replace("first", "second"))
    with pytest.raises(ValueError, match="does not match"):
        seal.open_record(path, code)


def test_two_records_that_say_the_same_have_different_fingerprints(tmp_path: Path) -> None:
    codes = set()
    for name in ("one.json", "two.json"):
        (tmp_path / name).write_text('{"changed": {}}')
        codes.add(seal.seal(tmp_path / name, tmp_path / "project"))
    assert len(codes) == 2


def test_record_inside_the_project_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside the project"):
        seal.seal(tmp_path / "data" / "record.json", tmp_path)


# The commands


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a project folder with invented minutes, their index and two questions."""
    path = tmp_path / "data" / "sandwell" / "cabinet" / "1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(list(RECORDS.values())))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(search, "make_embedder", lambda: lambda texts: [[1.0, 0.0]] * len(texts))
    monkeypatch.setattr(config, "OPENAI_API_KEY", "stand-in")
    search.build_index()
    use_questions(monkeypatch, "fixed")
    return tmp_path


def use_questions(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    """Replace the real questions with two invented ones."""
    invented = QuestionSet(status, (ANSWERED, UNANSWERED), "code")
    monkeypatch.setattr(command, "load_questions", lambda: invented)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Iterator[StandIn]:
    """Return a stand-in that the commands use as the real model."""
    stand_in = StandIn()
    monkeypatch.setattr(answers, "Model", lambda name: stand_in)
    yield stand_in
    assert stand_in.replies == []


def test_check_prints_the_status_and_fingerprints(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert command.main(["check"]) == 0
    printed = capsys.readouterr().out
    assert "2 questions, status: fixed" in printed
    assert f"The 2 agenda items they cite: {questions.minutes_fingerprint(RECORDS, [11, 12])}" in (
        printed
    )
    assert f"All 3 saved agenda items: {questions.minutes_fingerprint(RECORDS)}" in printed


@pytest.mark.parametrize("name", ["search", "answers"])
def test_draft_questions_cannot_be_scored(
    project: Path,
    model: StandIn,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    use_questions(monkeypatch, "draft")
    assert command.main([name]) == 1
    assert "still a draft" in capsys.readouterr().out
    assert model.sent == []


@pytest.mark.parametrize("name", ["check", "search", "answers"])
def test_question_about_an_item_that_is_not_saved_stops_the_command(
    project: Path,
    model: StandIn,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    missing = QuestionSet("fixed", (make_question(facts=((99,),), latest=()),), "code")
    monkeypatch.setattr(command, "load_questions", lambda: missing)
    assert command.main([name]) == 1
    assert "item 99 is not saved here" in capsys.readouterr().out


def test_answers_to_other_questions_or_minutes_are_not_used(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = {"questions": "other", "minutes": "other"}
    results.SavedResults(command.ANSWERS_FILE, settings).add("question 1, run 1", entry())
    assert command.main(["report"]) == 1
    assert "different questions" in capsys.readouterr().out
    assert command.main(["answers"]) == 1
    assert "different model and questions and minutes and instructions" in capsys.readouterr().out


def test_search_command_scores_all_three_ways(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert command.main(["search"]) == 0
    printed = capsys.readouterr().out
    for method in ("word", "meaning", "both"):
        assert f"{method}, every kind: all of it 1, part of it 0, none of it 0, of 1" in printed
    assert "  2, " not in printed


def test_answers_command_asks_everything_once_and_reports_it(
    project: Path, model: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = {"items": [{"item": 1, "quote": SENTENCE, "summary": "The library will open."}]}
    # Three searches and one with the right items, three with no answer, then three meetings.
    # Each meeting has an item with no usable summary, so it is asked about twice.
    model.replies = [GOOD_REPLY] * 4 + [NO_REPLY] * 3 + [summary, {"items": []}] * 3
    assert command.main(["answers"]) == 0
    saved = json.loads(command.ANSWERS_FILE.read_text())
    assert saved["settings"]["minutes"] == questions.minutes_fingerprint(RECORDS)
    assert list(saved["results"]) == [
        "question 1, run 1",
        "question 1, run 2",
        "question 1, run 3",
        "question 1, right items given",
        "question 2, run 1",
        "question 2, run 2",
        "question 2, run 3",
        "short meeting",
        "middling meeting",
        "longest meeting",
    ]
    given = model.sent[3]["agenda_items"]
    assert [item["title"] for item in given] == ["Library", "Library Hours"]
    assert command.main(["answers"]) == 0  # nothing is left to ask

    capsys.readouterr()
    assert command.main(["report"]) == 0
    printed = capsys.readouterr().out
    assert f"{SEARCHED}, no answer: {answer_scores.RIGHT_SILENCE} 3, of 3" in printed
    assert f"{GIVEN}, later change: not marked yet 1, of 1" in printed
    assert budget.read_spending() == pytest.approx(13 * budget.cost("gpt-6-luna", 1000, 100))


def test_answers_command_stops_at_the_limit_and_keeps_what_it_has(
    project: Path, model: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    model.replies = [GOOD_REPLY]
    model.tokens = (15_900_000, 0)
    assert command.main(["answers"]) == 1
    assert "Stopped. $1.59 is spent." in capsys.readouterr().out
    saved = json.loads(command.ANSWERS_FILE.read_text())
    assert list(saved["results"]) == ["question 1, run 1"]


def test_paid_commands_need_a_key(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    assert command.main(["answers"]) == 1
    assert "No key was found" in capsys.readouterr().out


def test_judge_and_compare_commands(
    project: Path,
    model: StandIn,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    claims = {"a": {"claim": CLAIM, "item": 11}, "b": {"claim": "The park will open.", "item": 13}}
    results.write_json(command.CLAIMS_FILE, claims)
    results.write_json(command.CLAIM_MARKS_FILE, {"a": "yes", "b": "no"})
    record = tmp_path_factory.mktemp("sealed") / "record.json"
    results.write_json(record, {"changed": {"b": "The park will close."}})

    model.replies = [{"verdict": "yes", "reason": ""}, {"verdict": "no", "reason": "Closed."}]
    assert command.main(["judge", "--model", "gpt-6.1-terra"]) == 0
    assert [sent["agenda_item"]["title"] for sent in model.sent] == ["Library", "Park"]

    capsys.readouterr()
    code = seal.seal(record, project)
    options = ["--model", "gpt-6.1-terra", "--record", str(record), "--fingerprint"]
    assert command.main(["compare", *options, code]) == 0
    printed = capsys.readouterr().out
    assert "all claims: caught 1 of 1 wrong claims, passed 1 of 1 good claims" in printed
    assert command.main(["compare", *options, "0" * 64]) == 1


def test_missing_file_gives_a_message_and_not_a_crash(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert command.main(["report"]) == 1
    assert "answers.json" in capsys.readouterr().out
