"""Repeat the random draw that started the first nine test questions.

Seven agenda items were drawn from each council, so that easy ones were not picked on purpose.
Nine of the 14 were then chosen by judgement, because they held a fact that a resident might
ask about. The same saved minutes always give the same draw.
"""

import random
import re
from collections.abc import Iterable

from modules.records import Record

DRAWN = 7
FEWEST_WORDS = 80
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
