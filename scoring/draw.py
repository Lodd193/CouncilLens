"""Repeat the two random draws used in the scoring.

The first draw started the first nine test questions.

Seven agenda items were drawn from each council, so that easy ones were not picked on purpose.
Nine of the 14 were then chosen by judgement, because they held a fact that a resident might
ask about. The same saved minutes always give the same draw.

The second draw picks 12 of the 24 questions, and one of the three replies to each. It is a sample
in case a person checks the marks. It was fixed before any answer was collected.
"""

import random
import re
from collections.abc import Iterable

from modules.records import Record
from scoring.answer_scores import SEARCHED, reply_names
from scoring.questions import Question

DRAWN = 7
FEWEST_WORDS = 80
REPLIES_SEED = "step 6 replies"
REPLIES_DRAWN = 12
ROUTINE = re.compile(
    r"apolog|declaration|^minutes|exclusion|additional items|matters arising|vote of thanks"
    r"|announcements|urgent",
    re.IGNORECASE,
)


def could_be_drawn(record: Record) -> bool:
    """Return True unless the item is routine business or very short."""
    words = (record["minutes_text"] + record["decision_text"]).split()
    return len(words) >= FEWEST_WORDS and not ROUTINE.search(record["item_title"])


def draw_items(records: Iterable[Record], council: str) -> list[Record]:
    """Return the items drawn for one council, from records in the order they are saved."""
    pool = [record for record in records if record["council"] == council and could_be_drawn(record)]
    return random.Random(f"step 6 {council}").sample(pool, min(DRAWN, len(pool)))


def draw_replies(questions: Iterable[Question]) -> list[str]:
    """Return the names of the replies drawn, one for each question drawn, in question order."""
    numbers = random.Random(REPLIES_SEED)
    drawn = numbers.sample(sorted(questions, key=lambda q: q.number), REPLIES_DRAWN)
    return [
        numbers.choice(reply_names(question, SEARCHED))
        for question in sorted(drawn, key=lambda q: q.number)
    ]
