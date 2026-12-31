"""Ask an AI judge whether claims are supported, and compare it with marks made by hand.

The judge sees one claim and the whole agenda item it cites. Some of the claims marked by
hand are changed on purpose to be wrong. Real and changed claims are always counted apart,
because a judge that only catches changed claims has not shown that it catches real mistakes.
"""

from collections import Counter
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from modules import answers
from modules.records import Record
from scoring.ranges import with_range
from scoring.results import Entry

YES, NO, NOT_SURE = "yes", "no", "not sure"
VERDICTS = (YES, NO, NOT_SURE)
# A different model from the one that writes the answers, so it is less likely to repeat a mistake.
MODEL = "gpt-6.1-terra"
ALL_CLAIMS = "all claims"
JUDGE_SCHEMA: answers.Schema = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "reason"],
    "additionalProperties": False,
}

# The most tokens the judge may use on one claim, counting its thinking. In the live check on
# 31 December 2026, the largest reply to a question used 1,877 tokens and wrote four points.
# The judge writes one sentence, but it is another model, so this allows about twice as much.
REPLY_LIMIT = 4_000

# The most claims in the one round that was agreed. Even if each one cited the longest saved item
# and every reply reached the limit above, they would cost less than the limit in budget.py.
MOST_CLAIMS = 30

# The judge is good enough if it catches 8 in 10 wrong claims and passes 9 in 10 good ones.
CATCHES_NEEDED = 8
PASSES_NEEDED = 9


def write_request(claim: str, record: Record) -> tuple[str, dict[str, Any], answers.Schema]:
    """Return what the judge is sent: its instructions, the claim with its item, and the form."""
    [item] = answers.describe_items({1: record})
    del item["number"]
    content = {"claim": claim, "agenda_item": item}
    return answers.read_prompt("judge_prompt.txt"), content, JUDGE_SCHEMA


def judge_claim(claim: str, record: Record, model: answers.LanguageModel) -> Entry:
    """Return the judge's verdict on one claim, and its reason."""
    reply = model.ask(*write_request(claim, record))
    if not isinstance(reply, dict) or reply.get("verdict") not in VERDICTS:
        raise answers.AnswerError(answers.UNREADABLE)
    return {"verdict": reply["verdict"], "reason": str(reply.get("reason", ""))}


@dataclass(frozen=True)
class Comparison:
    """How a judge did on one group of claims, taking the marks made by hand as right."""

    wrong: int  # claims marked "no" by hand
    caught: int  # of those, how many the judge also said "no" to
    good: int  # claims marked "yes" by hand
    passed: int  # of those, how many the judge also said "yes" to
    marked_unsure: int  # claims marked "not sure" by hand, which count towards neither score
    unsure: int  # claims the judge was not sure about
    errors: int  # claims the judge gave no usable reply for
    agreed: int  # claims where the judge said the same as the mark, "not sure" included
    total: int

    def good_enough(self) -> bool | None:
        """Say whether the judge can be used, or None with no wrong or no good claims."""
        if not self.wrong or not self.good:
            return None
        return (
            self.caught * 10 >= self.wrong * CATCHES_NEEDED
            and self.passed * 10 >= self.good * PASSES_NEEDED
        )


def check_marks(marks: Mapping[str, object]) -> None:
    """Stop if a mark typed by hand can't be used, and say which one it is."""
    for name, mark in marks.items():
        if mark not in VERDICTS:
            raise ValueError(
                f"the mark for claim {name} must be one of "
                f'"yes", "no" or "not sure", as in {{"{name}": "yes"}}, not {mark}'
            )


def check_count(claims: AbstractSet[str]) -> None:
    """Stop if there are more claims than were agreed for this round."""
    if len(claims) > MOST_CLAIMS:
        raise ValueError(
            f"there are {len(claims)} claims, but this round may judge {MOST_CLAIMS} at most"
        )


def check_claims(claims: AbstractSet[str], marks: Mapping[str, object]) -> None:
    """Stop unless these are only the claims marked by hand, and all of them are marked.

    Judging every claim the app made is a separate job, with its own cost to agree. This also
    makes sure that the marking is finished before anyone can see what the judge said.
    """
    check_count(claims)
    check_marks(marks)
    if claims != set(marks):
        names = ", ".join(sorted(claims ^ set(marks)))
        raise ValueError(
            "the judge is only asked about claims that have been marked by hand. "
            f"These have a claim or a mark, but not both: {names}"
        )


def compare(verdicts: Mapping[str, Entry], marks: Mapping[str, str]) -> Comparison:
    """Compare the judge with the marks. "Not sure" and errors never count as a success."""
    check_marks(marks)
    if set(verdicts) != set(marks):
        raise ValueError("the claims that were judged are not the claims that were marked")
    pairs = Counter((mark, verdicts[name].get("verdict")) for name, mark in marks.items())
    return Comparison(
        wrong=sum(count for (mark, _), count in pairs.items() if mark == NO),
        caught=pairs[NO, NO],
        good=sum(count for (mark, _), count in pairs.items() if mark == YES),
        passed=pairs[YES, YES],
        marked_unsure=sum(count for (mark, _), count in pairs.items() if mark == NOT_SURE),
        unsure=sum(count for (_, verdict), count in pairs.items() if verdict == NOT_SURE),
        errors=sum(count for (_, verdict), count in pairs.items() if verdict is None),
        agreed=sum(count for (mark, verdict), count in pairs.items() if mark == verdict),
        total=pairs.total(),
    )


def describe(
    verdicts: Mapping[str, Entry], marks: Mapping[str, str], changed: AbstractSet[str]
) -> list[str]:
    """Return the comparison as lines to print, for all claims and then each group."""
    if not changed <= set(marks):
        raise ValueError("the record of changed claims names a claim that was not marked")
    groups = {
        ALL_CLAIMS: set(marks),
        "real claims": set(marks) - changed,
        "changed claims": set(changed),
    }
    answers_to_print = {True: "yes", False: "no", None: "cannot be told from these claims"}
    lines = []
    for title, names in groups.items():
        result = compare(
            {name: entry for name, entry in verdicts.items() if name in names},
            {name: mark for name, mark in marks.items() if name in names},
        )
        lines.append(
            f"{title}: caught wrong claims {with_range(result.caught, result.wrong)}, "
            f"passed good claims {with_range(result.passed, result.good)}, "
            f"not sure {result.unsure}, errors {result.errors}, "
            f"marked not sure by hand {result.marked_unsure}. "
            f"Good enough: {answers_to_print[result.good_enough()]}"
        )
        # For all claims together, this would depend on how many were changed on purpose.
        if title != ALL_CLAIMS:
            agreed = with_range(result.agreed, result.total)
            lines.append(f"{title}: the judge agreed with the mark on {agreed}")
    missed = sum(marks[name] != NO for name in changed)
    lines.append(f"changed claims that were not marked wrong by hand: {missed}")
    return lines
