"""Run the scoring from the project folder. README.md gives the commands.

"check", "draw", "sample" and "search" are free and send nothing anywhere. "answers" and "judge"
send minutes to the AI model and cost money, up to the limit in scoring/budget.py. "report" and
"compare" only read what has been saved.
"""

import argparse
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import config
from modules import answers
from modules.records import Record
from modules.search import SearchIndex, load_records
from scoring import answer_scores, draw, judge, seal, search_scores
from scoring.budget import LIMIT_DOLLARS, LimitedModel, StopScoringError, read_spending
from scoring.questions import (
    FIXED,
    QuestionSet,
    by_item_id,
    check_items,
    fingerprint,
    indexed_records,
    load_questions,
    minutes_fingerprint,
)
from scoring.results import SCORING_DIR, Entry, read_json, read_results, require_parts
from scoring.rounds import RoundResults

PROJECT = Path(__file__).parent.parent
ANSWERS_FILE = SCORING_DIR / "answers.json"
ANSWER_MARKS_FILE = SCORING_DIR / "answer_marks.json"
CLAIMS_FILE = SCORING_DIR / "claims.json"
CLAIM_MARKS_FILE = SCORING_DIR / "claim_marks.json"


class CannotRunError(Exception):
    """Something has to be done first. The message says what."""


def judge_file(model: str) -> Path:
    """Return where one judge's verdicts are saved."""
    return SCORING_DIR / f"judge_{model}.json"


def require_items(questions: QuestionSet, records: dict[int, Record]) -> None:
    """Stop if any agenda item that the questions cite is missing."""
    problems = check_items(questions.questions, records)
    if problems:
        raise CannotRunError("\n".join(problems))


def fixed_questions() -> QuestionSet:
    """Return the questions, but only once they have been checked and fixed."""
    questions = load_questions()
    if questions.status != FIXED:
        raise CannotRunError("The questions are still a draft, so nothing can be scored yet.")
    return questions


@contextmanager
def ready_to_score() -> Iterator[tuple[QuestionSet, SearchIndex, dict[int, Record]]]:
    """Open the search and the fixed questions."""
    questions = fixed_questions()
    index = SearchIndex()
    try:
        records = indexed_records(index)
        require_items(questions, records)
        yield questions, index, records
    finally:
        index.close()


def paid_model(name: str, reply_limit: int = answers.MAX_REPLY_TOKENS) -> LimitedModel:
    """Return the real model, with the spending limit around it."""
    if not answers.has_key():
        raise CannotRunError(
            "No key was found. Add it to the .env file first. The README explains how."
        )
    print(f"This sends minutes to {name} and costs money. It stops at ${LIMIT_DOLLARS:.2f}.")
    return LimitedModel(name, answers.Model(name, reply_limit=reply_limit))


def check() -> list[str]:
    """Check the questions against the saved minutes, and return the fingerprints."""
    questions = load_questions()
    records = by_item_id(load_records())
    require_items(questions, records)
    cited = [item for question in questions.questions for item in question.items()]
    return [
        f"{len(questions.questions)} questions, status: {questions.status}",
        f"Questions: {questions.fingerprint}",
        f"The {len(set(cited))} agenda items they cite: {minutes_fingerprint(records, cited)}",
        f"All {len(records)} saved agenda items: {minutes_fingerprint(records)}",
    ]


def show_draw() -> list[str]:
    """Repeat the random draw behind the first nine questions, and return the items drawn."""
    records = load_records()
    return [
        f"{council}: item {record['item_id']}, {record['meeting_date']}, {record['item_title']}"
        for council in sorted({record["council"] for record in records})
        for record in draw.draw_items(records, council)
    ]


def show_sample() -> list[str]:
    """Repeat the random draw of replies, and return their names."""
    return draw.draw_replies(fixed_questions().questions)


def score_search() -> list[str]:
    """Score the search on the fixed questions."""
    with ready_to_score() as (questions, index, records):
        scores = search_scores.score_search(questions.questions, index)
    return [
        f"Questions: {questions.fingerprint}",
        f"Minutes: {minutes_fingerprint(records)}",
        *search_scores.describe(scores),
    ]


def ask_answers(name: str) -> list[str]:
    """Ask every question that has no saved result yet."""
    prompts = [answers.read_prompt(f"{kind}_prompt.txt") for kind in ("answer", "meeting")]
    with ready_to_score() as (questions, index, records):
        settings = {
            "model": name,
            "questions": questions.fingerprint,
            "minutes": minutes_fingerprint(records),
            "instructions": fingerprint(prompts),
        }
        results = RoundResults("answers", ANSWERS_FILE, settings)
        model = paid_model(name)
        requests = answer_scores.plan_requests(questions.questions, index, records, model)
        with results.started():
            answer_scores.run_requests(requests, results, model)
    return [f"Saved in {ANSWERS_FILE}. Spent on scoring so far: ${read_spending():.2f}"]


def report_answers() -> list[str]:
    """Count the saved answers, using the marks made by hand so far."""
    questions = load_questions()
    entries = read_results(ANSWERS_FILE, {"questions": questions.fingerprint})
    marks = read_json(ANSWER_MARKS_FILE) if ANSWER_MARKS_FILE.exists() else {}
    settings = [f"{name}: {value}" for name, value in read_json(ANSWERS_FILE)["settings"].items()]
    spent = f"Spent on scoring so far, at most: ${read_spending():.2f}"
    return [*settings, *answer_scores.describe(questions.questions, entries, marks), spent]


def read_claims() -> tuple[dict[str, Entry], dict[int, Record], dict[str, str]]:
    """Return the claims, the minutes, and fingerprints of the claims and the items they cite."""
    claims = read_json(CLAIMS_FILE)
    records = by_item_id(load_records())
    for name, entry in claims.items():
        require_parts(entry, ("claim", "item"), f"claim {name} in {CLAIMS_FILE}")
        if entry["item"] not in records:
            raise CannotRunError(f"Claim {name}: item {entry['item']} is not saved here")
    cited = [entry["item"] for entry in claims.values()]
    prints = {"claims": fingerprint(claims), "minutes": minutes_fingerprint(records, cited)}
    return claims, records, prints


def ask_judge(name: str) -> list[str]:
    """Ask the judge about every claim marked by hand that has no verdict from it yet."""
    fixed_questions()
    claims, records, prints = read_claims()
    if not CLAIM_MARKS_FILE.exists():
        raise CannotRunError(f"Mark the claims by hand first, in {CLAIM_MARKS_FILE}.")
    judge.check_claims(set(claims), read_json(CLAIM_MARKS_FILE))
    settings = {
        "model": name,
        **prints,
        "instructions": fingerprint(answers.read_prompt("judge_prompt.txt")),
        "reply limit": str(judge.REPLY_LIMIT),
    }
    results = RoundResults("judge", judge_file(name), settings)
    model = paid_model(name, judge.REPLY_LIMIT)
    requests = {
        claim: partial(judge.judge_claim, entry["claim"], records[entry["item"]], model)
        for claim, entry in claims.items()
    }
    with results.started():
        answer_scores.run_requests(requests, results, model)
    return [f"Saved in {judge_file(name)}. Spent on scoring so far: ${read_spending():.2f}"]


def compare_judge(name: str, record: Path, published: str) -> list[str]:
    """Compare a judge's verdicts with the marks made by hand, for the same claims."""
    _, _, prints = read_claims()
    verdicts = read_results(judge_file(name), prints)
    return judge.describe(
        verdicts, read_json(CLAIM_MARKS_FILE), seal.open_record(record, published)
    )


def read_command(arguments: list[str] | None) -> argparse.Namespace:
    """Return the command and its options."""
    parser = argparse.ArgumentParser(prog="python -m scoring", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="check the questions against the saved minutes")
    commands.add_parser("draw", help="repeat the random draw behind the first nine questions")
    commands.add_parser("sample", help="repeat the random draw of 12 replies")
    commands.add_parser("search", help="score the search")
    ask = commands.add_parser("answers", help="ask the questions (costs money)")
    ask.add_argument("--model", default=config.LLM_MODEL)
    commands.add_parser("report", help="count the saved answers")
    ask = commands.add_parser("judge", help="ask the judge about the claims (costs money)")
    ask.add_argument("--model", required=True)
    sealed = commands.add_parser("seal", help="print the fingerprint of a record")
    sealed.add_argument("record", type=Path)
    compared = commands.add_parser("compare", help="compare the judge with the marks")
    compared.add_argument("--model", required=True)
    compared.add_argument("--record", type=Path, required=True)
    compared.add_argument("--fingerprint", required=True)
    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> int:
    """Run one command. Return 0 if it finished, or 1 with a message if it could not."""
    options = read_command(arguments)
    commands: dict[str, Callable[[], list[str]]] = {
        "check": check,
        "draw": show_draw,
        "sample": show_sample,
        "search": score_search,
        "answers": lambda: ask_answers(options.model),
        "report": report_answers,
        "judge": lambda: ask_judge(options.model),
        "seal": lambda: [seal.seal(options.record, PROJECT)],
        "compare": lambda: compare_judge(options.model, options.record, options.fingerprint),
    }
    try:
        lines = commands[options.command]()
    except StopScoringError as error:
        print(f"Stopped. {error} The results so far are saved.")
        return 1
    except (CannotRunError, FileNotFoundError, ValueError) as error:
        print(error)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
