"""Ask an AI judge whether claims are supported, and compare it with marks made by hand.

The judge sees one claim and the whole agenda item it cites. Some of the claims marked by
hand are changed on purpose to be wrong. Real and changed claims are always counted apart,
because a judge that only catches changed claims has not shown that it catches real mistakes.
"""

from collections import Counter
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from modules import answers
from modules.records import Record
from scoring.results import Entry

YES, NO, NOT_SURE = "yes", "no", "not sure"
VERDICTS = (YES, NO, NOT_SURE)
JUDGE_SCHEMA: answers.Schema = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "reason"],
    "additionalProperties": False,
}

# The judge is good enough if it catches 8 in 10 wrong claims and passes 9 in 10 good ones.
CATCHES_NEEDED = 8
PASSES_NEEDED = 9


def judge_claim(claim: str, record: Record, model: answers.LanguageModel) -> Entry:
    """Return the judge's verdict on one claim, and its reason."""
    [item] = answers.describe_items({1: record})
    del item["number"]
    reply = model.ask(
        answers.read_prompt("judge_prompt.txt"),
        {"claim": claim, "agenda_item": item},
        JUDGE_SCHEMA,
    )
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

    def good_enough(self) -> bool | None:
        """Say whether the judge can be used, or None with no wrong or no good claims."""
        if not self.wrong or not self.good:
            return None
        return (
            self.caught * 10 >= self.wrong * CATCHES_NEEDED
            and self.passed * 10 >= self.good * PASSES_NEEDED
        )


def compare(verdicts: Mapping[str, Entry], marks: Mapping[str, str]) -> Comparison:
    """Compare the judge with the marks. "Not sure" and errors never count as a success."""
    unknown = set(marks.values()) - set(VERDICTS)
    if unknown:
        raise ValueError(f"a mark must be yes, no or not sure, not {', '.join(sorted(unknown))}")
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
    )


def describe(
    verdicts: Mapping[str, Entry], marks: Mapping[str, str], changed: AbstractSet[str]
) -> list[str]:
    """Return the comparison as lines to print, for all claims and then each group."""
    if not changed <= set(marks):
        raise ValueError("the record of changed claims names a claim that was not marked")
    groups = {
        "all claims": set(marks),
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
            f"{title}: caught {result.caught} of {result.wrong} wrong claims, "
            f"passed {result.passed} of {result.good} good claims, "
            f"not sure {result.unsure}, errors {result.errors}, "
            f"marked not sure by hand {result.marked_unsure}. "
            f"Good enough: {answers_to_print[result.good_enough()]}"
        )
    missed = sum(marks[name] != NO for name in changed)
    lines.append(f"changed claims that were not marked wrong by hand: {missed}")
    return lines
