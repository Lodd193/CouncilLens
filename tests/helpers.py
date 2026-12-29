"""Helpers shared by the search tests and the answer tests."""

from pathlib import Path

from modules.records import Record

APP_FILE = str(Path(__file__).parent.parent / "app.py")
LINK = "https://example.org/real"


def make_record(
    number: int,
    title: str,
    minutes: str,
    council: str = "Sandwell",
    day: str = "2022-06-22",
    decision: str = "",
    meeting_id: int = 1,
) -> Record:
    """Return an invented agenda item in the form the collector saves."""
    return {
        "council": council,
        "committee": "Cabinet",
        "meeting_id": meeting_id,
        "meeting_date": day,
        "item_id": number,
        "item_title": title,
        "minutes_text": minutes,
        "decision_text": decision,
        "source_url": f"{LINK}/{number}",
    }
