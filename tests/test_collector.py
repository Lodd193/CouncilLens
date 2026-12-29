"""Tests for the collector. They use the made-up feed in tests/feed, not the internet."""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import cast

import pytest
import requests

from modules import collector
from modules.records import Record

FEED_DIR = Path(__file__).parent / "feed"
TODAY = date(2026, 12, 28)
COUNCIL: collector.Council = {
    "name": "Sandwell",
    "address": "https://sandwell.moderngov.co.uk",
    "collect_from": "2021-01-01",
    "committees": [],
}
COMMITTEE: collector.Committee = {"name": "Cabinet", "id": 143}


class FakeResponse:
    """Stands in for the answer to one web request."""

    def __init__(self, text: str) -> None:
        """Keep the text in the form a website sends it."""
        self.content = text.encode("utf-8")

    def raise_for_status(self) -> None:
        """Do nothing, because these answers never have an error status."""


class FakeFeed:
    """Stands in for the web session and answers from the files in tests/feed."""

    def __init__(self) -> None:
        self.answers: dict[str, str | Exception] = {
            path.stem: path.read_text(encoding="utf-8") for path in FEED_DIR.glob("*.xml")
        }
        self.opened: list[str | int] = []

    def get(self, url: str, params: dict[str, str | int], timeout: int) -> FakeResponse:
        """Return the saved answer to a request, or raise it if it is an error."""
        assert url.startswith(COUNCIL["address"] + "/mgWebService.asmx/")
        if url.endswith("/GetMeetings"):
            assert params == {
                "lCommitteeId": 143,
                "sFromDate": "01/01/2021",
                "sToDate": "31/12/2027",
            }
            answer = self.answers["meetings"]
        else:
            assert url.endswith("/GetMeeting")
            self.opened.append(params["lMeetingId"])
            answer = self.answers[f"meeting_{params['lMeetingId']}"]
        if isinstance(answer, Exception):
            raise answer
        return FakeResponse(answer)

    def change(self, name: str, old: str, new: str) -> None:
        """Replace some text in one answer, to imitate a change or fault in the feed."""
        answer = self.answers[name]
        assert isinstance(answer, str) and old in answer
        self.answers[name] = answer.replace(old, new, 1)


@pytest.fixture
def feed(monkeypatch: pytest.MonkeyPatch) -> FakeFeed:
    """Return the made-up feed, without the pauses between requests."""
    monkeypatch.setattr(collector, "PAUSE_SECONDS", 0)
    return FakeFeed()


def collect(feed: FakeFeed, data_dir: Path) -> collector.Totals:
    """Collect the made-up feed as if today were 28 December 2026."""
    session = cast(requests.Session, feed)
    return collector.collect_committee(session, COUNCIL, COMMITTEE, data_dir, TODAY)


def saved_file(data_dir: Path, meeting_id: int) -> Path:
    """Return where a meeting is saved."""
    return data_dir / "sandwell" / "cabinet" / f"{meeting_id}.json"


def read_records(data_dir: Path, meeting_id: int) -> list[Record]:
    """Return the saved records of a meeting."""
    records: list[Record] = json.loads(saved_file(data_dir, meeting_id).read_text(encoding="utf-8"))
    return records


# Dates


def test_meeting_is_saved_with_its_own_date(feed: FakeFeed, tmp_path: Path) -> None:
    # The agenda items and linked document in this example carry other dates on purpose.
    collect(feed, tmp_path)
    records = read_records(tmp_path, 6231)
    assert [record["meeting_date"] for record in records] == ["2022-06-22"] * 4


def test_meeting_is_refused_if_its_date_differs_from_the_list(
    feed: FakeFeed, tmp_path: Path
) -> None:
    feed.change("meeting_6231", "22/06/2022", "23/06/2022")
    totals = collect(feed, tmp_path)
    assert [label for label, _ in totals.failed] == ["22/06/2022 (meeting 6231)"]
    assert not saved_file(tmp_path, 6231).exists()


# Skipping and counting


def test_only_meetings_with_minutes_are_saved(feed: FakeFeed, tmp_path: Path) -> None:
    totals = collect(feed, tmp_path)
    saved = {int(path.stem) for path in tmp_path.rglob("*.json")}
    # 6935 is marked "Moved" but has minutes, so it is kept.
    assert saved == {6231, 6417, 6935}
    assert totals.skipped == [
        ("cancelled", "12/10/2022 (meeting 6234)"),
        ("no minutes", "16/10/2024 (meeting 6962)"),
        ("in the future", "13/01/2027 (meeting 7344)"),
    ]


def test_cancelled_and_future_meetings_are_not_opened(feed: FakeFeed, tmp_path: Path) -> None:
    collect(feed, tmp_path)
    assert feed.opened == [6231, 6417, 6935, 6962]


def test_summary_counts(feed: FakeFeed, tmp_path: Path) -> None:
    totals = collect(feed, tmp_path)
    assert totals.listed == 6
    assert totals.saved == 3
    assert totals.items == 6
    assert totals.empty_items == 1
    assert totals.failed == []


def test_printed_summary_reports_empty_minutes(
    feed: FakeFeed, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    collector.print_totals(collect(feed, tmp_path))
    assert "Agenda items with empty minutes: 1" in capsys.readouterr().out


# Text


def test_record_holds_plain_text(feed: FakeFeed, tmp_path: Path) -> None:
    collect(feed, tmp_path)
    assert read_records(tmp_path, 6231)[2] == {
        "council": "Sandwell",
        "committee": "Cabinet",
        "meeting_id": 6231,
        "meeting_date": "2022-06-22",
        "item_id": 1003,
        "item_title": "Repairs & Planting at Example Park",
        "minutes_text": (
            "Approval was sought to repair the café roof.\n"
            "Two quotes were compared.\n"
            "Work | Cost\n"
            "Roof | £12,000"
        ),
        "decision_text": "That the roof repair be approved.",
        "source_url": "https://sandwell.moderngov.co.uk/ieListDocuments.aspx?MId=6231",
    }


def test_word_wrap_and_blank_paragraphs_are_removed(feed: FakeFeed, tmp_path: Path) -> None:
    collect(feed, tmp_path)
    record = read_records(tmp_path, 6231)[0]
    assert record["item_title"] == "Chair's Announcements"
    assert record["minutes_text"] == "The Chair welcomed everyone to the meeting."


def test_private_item_is_saved_with_empty_text(feed: FakeFeed, tmp_path: Path) -> None:
    collect(feed, tmp_path)
    record = read_records(tmp_path, 6231)[3]
    assert record["item_title"] == "Example Private Contract"
    assert record["minutes_text"] == ""
    assert record["decision_text"] == ""


# Bad answers from the feed


def lose_connection(feed: FakeFeed) -> None:
    """Imitate a lost connection."""
    feed.answers["meeting_6231"] = requests.ConnectionError("no connection")


def send_broken_xml(feed: FakeFeed) -> None:
    """Imitate an answer that stops partway through."""
    feed.answers["meeting_6231"] = "<meeting><meetingid>"


def send_another_meeting(feed: FakeFeed) -> None:
    """Imitate an answer about a different meeting."""
    # The date still matches, so only the meeting number gives it away.
    feed.change("meeting_6231", "<meetingid>6231<", "<meetingid>9999<")


def lose_the_minutes(feed: FakeFeed) -> None:
    """Imitate an answer whose minutes have gone."""
    answer = str(feed.answers["meeting_6231"])
    feed.answers["meeting_6231"] = answer.replace("minutesnonemptyhtmlbody", "missing")


@pytest.mark.parametrize(
    "fault", [lose_connection, send_broken_xml, send_another_meeting, lose_the_minutes]
)
def test_saved_minutes_are_kept_when_the_feed_goes_wrong(
    feed: FakeFeed, tmp_path: Path, fault: Callable[[FakeFeed], None]
) -> None:
    collect(feed, tmp_path)
    before = read_records(tmp_path, 6231)

    fault(feed)
    totals = collect(feed, tmp_path)

    assert [label for label, _ in totals.failed] == ["22/06/2022 (meeting 6231)"]
    assert totals.saved == 2
    assert read_records(tmp_path, 6231) == before


def test_saved_minutes_are_removed_when_a_meeting_is_cancelled(
    feed: FakeFeed, tmp_path: Path
) -> None:
    collect(feed, tmp_path)
    feed.change("meeting_6231", "Confirmed", "Cancelled")
    collect(feed, tmp_path)
    assert not saved_file(tmp_path, 6231).exists()


def test_unsafe_meeting_number_cannot_reach_other_files(feed: FakeFeed, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    other_file = tmp_path / "other.json"
    other_file.write_text("keep me", encoding="utf-8")
    feed.change("meetings", "<meetingid>6234<", "<meetingid>../../../other<")

    totals = collect(feed, data_dir)

    assert other_file.read_text(encoding="utf-8") == "keep me"
    assert len(totals.failed) == 1


def test_empty_meeting_list_is_an_error(feed: FakeFeed, tmp_path: Path) -> None:
    feed.answers["meetings"] = "<getmeetings></getmeetings>"
    with pytest.raises(ValueError, match="no meetings"):
        collect(feed, tmp_path)
