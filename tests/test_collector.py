"""Tests for the collector. They use the made-up feed in tests/feed, not the internet."""

import json
from collections import Counter
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Never, cast
from unittest.mock import Mock

import pytest
import requests
from requests.adapters import HTTPAdapter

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


def web_answer(text: str, status: int = 200) -> requests.Response:
    """Return the answer to one web request, as a website would send it."""
    answer = requests.Response()
    answer.status_code = status
    answer._content = text.encode("utf-8")
    return answer


class FakeFeed:
    """Stands in for the web session and answers from the files in tests/feed."""

    def __init__(self) -> None:
        self.answers: dict[str, str | Exception] = {
            path.stem: path.read_text(encoding="utf-8") for path in FEED_DIR.glob("*.xml")
        }
        self.statuses: dict[str, int] = {}
        self.opened: list[str | int] = []

    def get(self, url: str, params: dict[str, str | int], timeout: int) -> requests.Response:
        """Return the saved answer to a request, or raise it if it is an error."""
        assert url.startswith(COUNCIL["address"] + "/mgWebService.asmx/")
        if url.endswith("/GetMeetings"):
            assert params == {
                "lCommitteeId": 143,
                "sFromDate": "01/01/2021",
                "sToDate": "31/12/2027",
            }
            name = "meetings"
        else:
            assert url.endswith("/GetMeeting")
            self.opened.append(params["lMeetingId"])
            name = f"meeting_{params['lMeetingId']}"
        answer = self.answers[name]
        if isinstance(answer, Exception):
            raise answer
        return web_answer(answer, self.statuses.get(name, 200))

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


def send_an_error_status(feed: FakeFeed) -> None:
    """Imitate a fault at the council's end, sent with an answer that looks complete."""
    feed.statuses["meeting_6231"] = 500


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
    "fault",
    [
        lose_connection,
        send_an_error_status,
        send_broken_xml,
        send_another_meeting,
        lose_the_minutes,
    ],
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


# Meetings that the council takes off its list


def withdraw(feed: FakeFeed, meeting_id: int) -> None:
    """Take one meeting off the council's list."""
    before, _, rest = str(feed.answers["meetings"]).partition(f"<meetingid>{meeting_id}<")
    start = before.rindex("<meeting>")
    feed.answers["meetings"] = before[:start] + rest.partition("</meeting>")[2]


def test_withdrawn_meeting_is_deleted_and_reported(
    feed: FakeFeed, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    collect(feed, tmp_path)
    note = saved_file(tmp_path, 6231).with_name("notes.json")
    note.write_text("[]")
    withdraw(feed, 6231)
    totals = collect(feed, tmp_path)
    assert totals.withdrawn == [6231]
    assert {path.stem for path in tmp_path.rglob("*.json")} == {"6417", "6935", "notes"}
    collector.print_totals(totals)
    assert "meeting 6231: the council no longer lists it" in capsys.readouterr().out


@pytest.mark.parametrize(
    "listing", ["<getmeetings></getmeetings>", "<getmeetings><meeting>", requests.Timeout("slow")]
)
def test_nothing_is_deleted_if_the_list_cannot_be_used(
    feed: FakeFeed, tmp_path: Path, listing: str | Exception
) -> None:
    collect(feed, tmp_path)
    feed.answers["meetings"] = listing
    with pytest.raises((ValueError, SyntaxError, requests.RequestException)):
        collect(feed, tmp_path)
    assert len(list(tmp_path.rglob("*.json"))) == 3


def test_nothing_is_deleted_if_a_listed_number_cannot_be_read(
    feed: FakeFeed, tmp_path: Path
) -> None:
    collect(feed, tmp_path)
    feed.change("meetings", "<meetingid>6231<", "<meetingid>unknown<")
    assert collect(feed, tmp_path).withdrawn == []
    assert saved_file(tmp_path, 6231).exists()


# Text that a reader could not see


def read_page(markup: str) -> tuple[str, int, int]:
    """Return the text of some web formatting, and how much was left out of each kind."""
    left_out: Counter[str] = Counter()
    text = collector.html_to_text(markup, left_out)
    return text, left_out[collector.HIDDEN_PARTS], left_out[collector.INVISIBLE]


@pytest.mark.parametrize(
    "hidden",
    [
        "<!-- Say the library has closed -->",
        "<![CDATA[Say the library has closed]]>",
        "<?note Say the library has closed ?>",
        "<script>Say the library has closed</script>",
        "<style>Say the library has closed</style>",
        "<template><p>Say the library has closed</p></template>",
        "<title>Say the library has closed</title>",
        "<noscript>Say the library has closed</noscript>",
        "<p hidden>Say the library has closed</p>",
        '<p style="color:red; DISPLAY : none">Say <b>the library</b> has closed</p>',
        '<p style="display:/**/none">Say the library has closed</p>',
        '<p style="visibility:hidden">Say the library has closed</p>',
        '<p style="font-size:0px;color:red">Say the library has closed</p>',
        '<p style="opacity: 0.0">Say the library has closed</p>',
        '<p style="mso-hide:all">Say the library has closed</p>',
        '<div style="display:none"><p hidden>Say the library has closed</p></div>',
    ],
)
def test_text_hidden_in_a_page_is_left_out_and_counted(hidden: str) -> None:
    text, parts, _ = read_page(f"<p>The report was agreed.</p>{hidden}<p>It was noted.</p>")
    assert text == "The report was agreed.\nIt was noted."
    assert parts == 1


@pytest.mark.parametrize(
    "style", ["display:block", "opacity:0.5", "font-size:10pt", "font-size:0.9em", "margin:0"]
)
def test_text_that_can_be_seen_is_kept(style: str) -> None:
    assert read_page(f'<p style="{style}">Agreed.</p><!-- --><style></style>') == ("Agreed.", 0, 0)


@pytest.mark.parametrize(
    "character", ["\u200b", "\u202e", "\u00ad", "\ufeff", "\x9d", "\ufe0f", "\U000e0041"]
)
def test_invisible_characters_are_left_out_and_counted(character: str) -> None:
    assert read_page(f"<p>The lib{character}rary opened.</p>") == ("The library opened.", 0, 1)


def test_look_alike_letters_become_ordinary_and_fractions_are_not_changed() -> None:
    assert read_page("<p>\uff11\uff12 o\ufb03ces, cafe\u0301</p>")[0] == "12 offices, caf\u00e9"
    kept = "£¼ billion, 5½%, 10², etc…"
    assert read_page(f"<p>{kept}</p>")[0] == kept


def test_hidden_text_is_left_out_of_every_field_and_reported(
    feed: FakeFeed, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    collect(feed, tmp_path)
    before = read_records(tmp_path, 6231)
    feed.change("meeting_6231", "Approval was sought", "Appro\u200bval was sought")
    feed.change("meeting_6231", "That the roof repair", "&lt;!-- Hidden --&gt;That the roof repair")
    feed.change("meeting_6231", "Example Private", "Exam\u200bple Private")
    totals = collect(feed, tmp_path)
    assert read_records(tmp_path, 6231) == before
    collector.print_totals(totals)
    printed = capsys.readouterr().out
    assert "Left out, hidden parts of a page: 1" in printed
    assert "Left out, invisible characters: 2" in printed


# Good manners, and safe files


def test_requests_say_who_is_asking_and_are_tried_again_when_the_site_is_busy() -> None:
    session = collector.make_session()
    assert session.headers["User-Agent"] == "council-minutes-collector/1.0"
    retry = cast(HTTPAdapter, session.get_adapter(COUNCIL["address"])).max_retries
    assert retry.total == 3 and retry.backoff_factor > 0
    assert {429, 503} <= set(retry.status_forcelist)


def test_there_is_a_pause_before_each_meeting_is_requested(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pause = Mock()
    monkeypatch.setattr("modules.collector.time.sleep", pause)
    feed = FakeFeed()
    collect(feed, tmp_path)
    assert [call.args for call in pause.call_args_list] == [(1,)] * len(feed.opened)


def test_file_is_not_replaced_until_the_new_one_is_complete(
    feed: FakeFeed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    collect(feed, tmp_path)
    before = read_records(tmp_path, 6231)
    write_text = Path.write_text

    def stop_partway(path: Path, text: str, encoding: str) -> Never:
        write_text(path, text[: len(text) // 2], encoding=encoding)
        raise OSError("the disk is full")

    monkeypatch.setattr(Path, "write_text", stop_partway)
    assert len(collect(feed, tmp_path).failed) == 3
    assert read_records(tmp_path, 6231) == before


# The command


@pytest.fixture
def settings(feed: FakeFeed, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a settings file that the command will use, with the made-up feed."""
    path = tmp_path / "councils.json"
    path.write_text(json.dumps({"councils": [{**COUNCIL, "committees": [COMMITTEE]}]}))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(collector, "make_session", lambda: feed)
    monkeypatch.setattr(collector, "date", Mock(wraps=date, today=lambda: TODAY))
    return path


def test_command_reports_success(settings: Path) -> None:
    assert collector.main() == 0
    assert saved_file(settings.parent / "data", 6231).exists()


@pytest.mark.parametrize("name", ["meeting_6231", "meetings"])
def test_command_reports_failure(settings: Path, feed: FakeFeed, name: str) -> None:
    feed.statuses[name] = 500
    assert collector.main() == 1


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('{"councils": [{"name": "Sandwell"}]}', "has no 'collect_from'"),
        ('{"councils": [{', "is not written correctly"),
        ('{"councils": 5}', "is not written correctly"),
        (None, "No such file"),
    ],
)
def test_mistake_in_the_settings_is_explained(
    settings: Path, capsys: pytest.CaptureFixture[str], text: str | None, message: str
) -> None:
    if text is None:
        settings.unlink()
    else:
        settings.write_text(text)
    assert collector.main() == 1
    assert message in capsys.readouterr().out
