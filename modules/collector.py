"""Collect council minutes from the ModernGov data feed.

Run from the project folder with:

    python -m modules.collector

The councils and committees to collect are listed in councils.json. Each meeting
is saved as one JSON file, holding one record per agenda item, in:

    data/<council>/<committee>/<meeting id>.json

If a council takes a meeting off its list, the saved copy is deleted. Text that a reader could
not see on the council's page is left out, and counted in the summary.
"""

import html
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import TypedDict

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from modules.plain_text import count_invisible, remove_hidden_parts, visible_text
from modules.records import Record

SETTINGS_FILE = Path("councils.json")
DATA_DIR = Path("data")

USER_AGENT = "council-minutes-collector/1.0"
TIMEOUT_SECONDS = 60
PAUSE_SECONDS = 1

# Only cancelled meetings are skipped by status. A "Moved" meeting can still have
# taken place: Sandwell Cabinet on 17 July 2024 is marked "Moved" and has full minutes.
SKIPPED_STATUSES = {"Cancelled"}

HIDDEN_PARTS, INVISIBLE = "hidden parts of a page", "invisible characters"

BLOCK_TAGS = ["p", "div", "li", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6"]


class Committee(TypedDict):
    """A committee to collect, and its number in the council's feed."""

    name: str
    id: int


class Council(TypedDict):
    """A council to collect, as written in councils.json."""

    name: str
    address: str
    collect_from: str
    committees: list[Committee]


@dataclass
class Totals:
    """What happened when a committee was collected."""

    listed: int = 0
    saved: int = 0
    items: int = 0
    empty_items: int = 0
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (reason, meeting)
    failed: list[tuple[str, str]] = field(default_factory=list)  # (meeting, error)
    withdrawn: list[int] = field(default_factory=list)  # meetings no longer listed
    left_out: Counter[str] = field(default_factory=Counter)  # text a reader could not see


def make_session() -> requests.Session:
    """Return a web session that retries when the council's site is busy."""
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_xml(
    session: requests.Session, address: str, method: str, params: dict[str, str | int]
) -> ET.Element:
    """Ask the feed one question and return the answer as an XML element."""
    url = f"{address}/mgWebService.asmx/{method}"
    response = session.get(url, params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return ET.fromstring(response.content)


def read_field(element: ET.Element, name: str) -> str:
    """Return the text of a field directly inside an element, or an empty string."""
    return (element.findtext(name) or "").strip()


def parse_date(text: str) -> date:
    """Turn a feed date (day/month/year) into a date."""
    return datetime.strptime(text, "%d/%m/%Y").date()


def clean_line(text: str) -> str:
    """Turn every run of spaces, tabs and line breaks into a single space."""
    return re.sub(r"\s+", " ", text).strip()


def html_to_text(markup: str, left_out: Counter[str]) -> str:
    """Turn web formatting into plain text, with one line per paragraph or table row.

    Anything that a reader could not see is left out, and added to the count.
    """
    soup = BeautifulSoup(markup, "html.parser")
    left_out[HIDDEN_PARTS] += remove_hidden_parts(soup)
    left_out[INVISIBLE] += count_invisible(soup.get_text())

    # Line breaks in the source are only word wrap, so they become spaces.
    for node in soup.find_all(string=True):
        node.replace_with(re.sub(r"\s+", " ", visible_text(node)))

    for cell in soup.find_all(["td", "th"]):
        cell.string = clean_line(cell.get_text(" ")) + " | "
    for line_break in soup.find_all("br"):
        line_break.replace_with("\n")
    for block in soup.find_all(BLOCK_TAGS):
        block.insert_before("\n")
        block.insert_after("\n")

    lines = (clean_line(line).removesuffix("|").strip() for line in soup.get_text().split("\n"))
    return "\n".join(line for line in lines if line)


def read_title(item: ET.Element, left_out: Counter[str]) -> str:
    """Return the title of an agenda item. It arrives escaped twice, such as "Leader&#39;s"."""
    title = html.unescape(read_field(item, "agendaitemtitle"))
    left_out[INVISIBLE] += count_invisible(title)
    return clean_line(visible_text(title))


def build_records(
    meeting: ET.Element, council: Council, committee: Committee, left_out: Counter[str]
) -> list[Record]:
    """Return one record per agenda item for a meeting. Count any text that was left out."""
    meeting_id = int(read_field(meeting, "meetingid"))
    # The date also appears inside every agenda item. This one is the meeting's own.
    meeting_date = parse_date(read_field(meeting, "meetingdate")).isoformat()

    return [
        {
            "council": council["name"],
            "committee": committee["name"],
            "meeting_id": meeting_id,
            "meeting_date": meeting_date,
            "item_id": int(read_field(item, "agendaitemid")),
            "item_title": read_title(item, left_out),
            "minutes_text": html_to_text(read_field(item, "minutesnonemptyhtmlbody"), left_out),
            "decision_text": html_to_text(read_field(item, "decisionnonemptyhtmlbody"), left_out),
            "source_url": f"{council['address']}/ieListDocuments.aspx?MId={meeting_id}",
        }
        for item in meeting.iterfind("agendaitems/agendaitem")
    ]


def save_records(path: Path, records: list[Record]) -> None:
    """Save records as JSON, replacing the old file only once the new one is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def reason_to_skip(status: str, meeting_date: date, today: date) -> str | None:
    """Return why a listed meeting should not be opened, or None if it should be."""
    if status in SKIPPED_STATUSES:
        return status.lower()
    if meeting_date > today:
        return "in the future"
    return None


def folder_name(name: str) -> str:
    """Turn the name of a council or committee into a safe folder name."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def read_meeting(
    session: requests.Session,
    council: Council,
    committee: Committee,
    meeting_id: int,
    listed_date: date,
    today: date,
    left_out: Counter[str],
) -> tuple[list[Record], str | None]:
    """Fetch one meeting. Return its records, and the reason if it should be skipped."""
    time.sleep(PAUSE_SECONDS)
    meeting = fetch_xml(session, council["address"], "GetMeeting", {"lMeetingId": meeting_id})
    if int(read_field(meeting, "meetingid")) != meeting_id:
        raise ValueError("the feed returned a different meeting")
    if parse_date(read_field(meeting, "meetingdate")) != listed_date:
        raise ValueError("the meeting's date does not match the meeting list")
    # The status may have changed since the list was read.
    reason = reason_to_skip(read_field(meeting, "meetingstatus"), listed_date, today)
    records = build_records(meeting, council, committee, left_out)
    if reason is None and not any(record["minutes_text"] for record in records):
        if read_field(meeting, "minutepublished") == "True":
            raise ValueError("the feed says minutes are published but sent none")
        reason = "no minutes"
    return records, reason


def delete_withdrawn(folder: Path, meetings: list[ET.Element]) -> list[int]:
    """Delete saved meetings that the council no longer lists, and return their numbers.

    If any listed number can't be read, nothing is deleted, because it might be one of them.
    """
    listed = {read_field(meeting, "meetingid") for meeting in meetings}
    if not all(number.isdecimal() for number in listed):
        return []
    saved = sorted(path for path in folder.glob("*.json") if path.stem.isdecimal())
    withdrawn = [path for path in saved if path.stem not in listed]
    for path in withdrawn:
        path.unlink()
    return [int(path.stem) for path in withdrawn]


def collect_committee(
    session: requests.Session,
    council: Council,
    committee: Committee,
    data_dir: Path = DATA_DIR,
    today: date | None = None,
) -> Totals:
    """Collect every meeting of one committee and return what happened."""
    today = today or date.today()
    folder = data_dir / folder_name(council["name"]) / folder_name(committee["name"])

    listing = fetch_xml(
        session,
        council["address"],
        "GetMeetings",
        {
            "lCommitteeId": committee["id"],
            "sFromDate": date.fromisoformat(council["collect_from"]).strftime("%d/%m/%Y"),
            "sToDate": f"31/12/{today.year + 1}",
        },
    )
    meetings = list(listing.iter("meeting"))
    if not meetings:
        raise ValueError("the feed listed no meetings, so check the committee number")
    totals = Totals(listed=len(meetings), withdrawn=delete_withdrawn(folder, meetings))

    for listed in meetings:
        label = f"{read_field(listed, 'meetingdate')} (meeting {read_field(listed, 'meetingid')})"
        try:
            # The number becomes a file name, so anything that is not a number is refused.
            meeting_id = int(read_field(listed, "meetingid"))
            path = folder / f"{meeting_id}.json"
            listed_date = parse_date(read_field(listed, "meetingdate"))
            records: list[Record] = []
            reason = reason_to_skip(read_field(listed, "meetingstatus"), listed_date, today)
            if reason is None:
                records, reason = read_meeting(
                    session, council, committee, meeting_id, listed_date, today, totals.left_out
                )
            if reason:
                # Remove any copy saved before the meeting was cancelled or withdrawn.
                path.unlink(missing_ok=True)
                totals.skipped.append((reason, label))
                continue
            save_records(path, records)
        except (OSError, ET.ParseError, ValueError) as error:
            # OSError covers both web request errors and problems saving the file.
            # A copy saved by an earlier run is left in place.
            totals.failed.append((label, str(error)))
            print(f"  Failed: {label}")
            continue

        empty = sum(not record["minutes_text"] for record in records)
        totals.saved += 1
        totals.items += len(records)
        totals.empty_items += empty
        print(f"  Saved: {label}, {len(records)} agenda items, {empty} with empty minutes")

    return totals


def print_totals(totals: Totals) -> None:
    """Print what was saved, skipped and failed, so that gaps in the minutes are seen."""
    print("\nSummary")
    print(f"  Meetings listed:  {totals.listed}")
    print(f"  Meetings saved:   {totals.saved}")
    print(f"  Meetings skipped: {len(totals.skipped)}")
    for reason in sorted({reason for reason, _ in totals.skipped}):
        labels = [label for why, label in totals.skipped if why == reason]
        print(f"    {reason}: {len(labels)}")
        if reason != "in the future":
            for label in labels:
                print(f"      {label}")
    print(f"  Meetings failed:  {len(totals.failed)}")
    for label, error in totals.failed:
        print(f"    {label}: {error}")
    print(f"  Meetings deleted: {len(totals.withdrawn)}")
    for number in totals.withdrawn:
        print(f"    meeting {number}: the council no longer lists it")
    print(f"  Agenda items saved: {totals.items}")
    print(f"  Agenda items with empty minutes: {totals.empty_items}")
    for kind in (HIDDEN_PARTS, INVISIBLE):
        print(f"  Left out, {kind}: {totals.left_out[kind]}")


def read_settings(path: Path = SETTINGS_FILE) -> list[Council]:
    """Return the councils to collect, or say what is missing from the settings file."""
    try:
        councils: list[Council] = json.loads(path.read_text(encoding="utf-8"))["councils"]
        for council in councils:
            date.fromisoformat(council["collect_from"])
            _ = council["name"], council["address"]
            _ = [(committee["name"], committee["id"]) for committee in council["committees"]]
    except KeyError as error:
        raise ValueError(f"{path} has no {error} where one is needed") from error
    except (TypeError, ValueError) as error:
        raise ValueError(f"{path} is not written correctly: {error}") from error
    return councils


def main() -> int:
    """Collect every committee in the settings file. Return 1 if anything failed."""
    try:
        councils = read_settings()
    except (OSError, ValueError) as error:
        print(f"Could not read the settings: {error}")
        return 1
    session = make_session()
    any_failed = False

    for council in councils:
        for committee in council["committees"]:
            print(f"\nCollecting {council['name']} {committee['name']}")
            try:
                totals = collect_committee(session, council, committee)
            except (OSError, ET.ParseError, ValueError) as error:
                # OSError covers web request errors, and problems deleting a file.
                print(f"  Could not collect this committee: {error}")
                any_failed = True
                continue
            print_totals(totals)
            any_failed = any_failed or bool(totals.failed)

    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
