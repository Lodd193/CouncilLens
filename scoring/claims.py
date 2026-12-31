"""Read the claims for the judge, and the marks made by hand.

A claim's name is a short code made from the claim itself. So neither the names nor their order
say which claims were changed on purpose, and a mark can't end up beside another claim if the
file is replaced.
"""

from collections.abc import Collection, Mapping
from pathlib import Path

from modules.records import Record
from modules.search import item_text, load_records
from scoring import budget, judge
from scoring.questions import by_item_id, fingerprint, minutes_fingerprint
from scoring.results import SCORING_DIR, Entry, read_json, require_parts

CLAIMS_FILE = SCORING_DIR / "claims.json"
CLAIM_MARKS_FILE = SCORING_DIR / "claim_marks.json"
JUDGE_FILES = "judge_*.json"
# What the marking sheet needs. Anything more could give away which claims were changed.
PARTS = ("claim", "item", "passage")


def judge_file(model: str) -> Path:
    """Return where one judge's verdicts are saved."""
    return SCORING_DIR / JUDGE_FILES.replace("*", model)


def read_claims() -> tuple[dict[str, Entry], dict[int, Record], dict[str, str]]:
    """Return the claims, the minutes, and fingerprints of the claims and the items they cite."""
    if not CLAIMS_FILE.exists():
        raise ValueError(f"There is no claims file yet. It should be saved as {CLAIMS_FILE}.")
    claims = read_json(CLAIMS_FILE)
    records = by_item_id(load_records())
    for name, entry in claims.items():
        require_parts(entry, ("claim", "item"), f"claim {name} in {CLAIMS_FILE}")
        if entry["item"] not in records:
            raise ValueError(f"Claim {name}: item {entry['item']} is not saved here")
    cited = [entry["item"] for entry in claims.values()]
    prints = {"claims": fingerprint(claims), "minutes": minutes_fingerprint(records, cited)}
    return claims, records, prints


def read_marks() -> dict[str, str]:
    """Return the marks made by hand so far."""
    return read_json(CLAIM_MARKS_FILE) if CLAIM_MARKS_FILE.exists() else {}


def judge_started() -> bool:
    """Say whether the judge has given a verdict, or been sent a request that may be charged."""
    recorded = budget.SPENDING_FILE.exists() and "judge" in read_json(budget.SPENDING_FILE)
    return recorded or any(SCORING_DIR.glob(JUDGE_FILES))


def claim_name(entry: Mapping[str, object]) -> str:
    """Return the name of a claim: a code that says nothing about where it came from."""
    return fingerprint(entry)[:8]


def one_line(text: str) -> str:
    """Return text with every run of spaces and new lines as one space."""
    return " ".join(text.split())


def check_sheet(claims: Mapping[str, Entry], records: Mapping[int, Record]) -> None:
    """Stop if the claims file could show which claims were changed, or can't be marked."""
    if not claims:
        raise ValueError(f"{CLAIMS_FILE} holds no claims")
    judge.check_count(set(claims))
    for name, entry in claims.items():
        if set(entry) != set(PARTS):
            raise ValueError(f"claim {name} should have these parts only: {', '.join(PARTS)}")
        if name != claim_name(entry):
            raise ValueError(f"claim {name} should be named {claim_name(entry)}")
        for part in ("claim", "passage"):
            if not isinstance(entry[part], str) or not entry[part].strip():
                raise ValueError(f"claim {name} has no words for its {part}")
        if one_line(entry["passage"]) not in one_line(item_text(records[entry["item"]])):
            raise ValueError(f"claim {name}: the passage is not in item {entry['item']}")


def most_to_judge(
    model: str, names: Collection[str], claims: Mapping[str, Entry], records: Mapping[int, Record]
) -> float:
    """Return the most that judging these claims can cost, in dollars."""
    return sum(
        budget.most_for_request(
            model,
            *judge.write_request(claims[name]["claim"], records[claims[name]["item"]]),
            judge.REPLY_LIMIT,
        )
        for name in names
    )
