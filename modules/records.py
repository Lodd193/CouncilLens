"""The shape of a saved agenda item, shared by the collector, the search and the answers."""

from typing import TypedDict


class Record(TypedDict):
    """One agenda item, as saved in data/. PLAN.md explains each field."""

    council: str
    committee: str
    meeting_id: int
    meeting_date: str
    item_id: int
    item_title: str
    minutes_text: str
    decision_text: str
    source_url: str


RECORD_FIELDS = tuple(Record.__annotations__)
