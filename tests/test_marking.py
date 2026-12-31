"""Tests for the marking sheet.

They use invented minutes and invented claims, and need no internet or key.
"""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from scoring import __main__ as command
from scoring import budget, claims, judge, results
from tests.helpers import make_record

SHEET = str(command.PROJECT / "marking.py")
WORDS = "The library will open on Saturdays from 3 April."
RECORDS = [
    make_record(11, "Library", f"Councillors asked about costs. {WORDS} **Bold** [link](x)."),
    make_record(12, "Park", "The park will close.\nIt will open again in May.", decision="Agreed."),
]


def claim(text: str, item: int = 11, passage: str = WORDS) -> results.Entry:
    """Return an invented claim as it is written in the file."""
    return {"claim": text, "item": item, "passage": passage}


CLAIMS = [
    claim("The library opens on Saturdays from 3 April."),
    claim("**The library** [opens](x) on Sundays."),
    claim("The park is closing.", 12, "The park will close. It will open again in May."),
]


@pytest.fixture
def entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, results.Entry]:
    """Set up a project folder with invented minutes and claims. Return the claims by name."""
    monkeypatch.chdir(tmp_path)
    results.write_json(tmp_path / "data" / "sandwell" / "cabinet" / "1.json", RECORDS)
    named = {claims.claim_name(entry): entry for entry in CLAIMS}
    results.write_json(claims.CLAIMS_FILE, named)
    return named


def open_sheet() -> AppTest:
    """Open the marking sheet as if for the first time that day."""
    return AppTest.from_file(SHEET, default_timeout=30).run()


def press(sheet: AppTest, label: str) -> AppTest:
    """Press the button with this label."""
    [button] = [button for button in sheet.button if button.label == label]
    return button.click().run()


def shown(sheet: AppTest) -> str:
    """Return everything the page says, as one text."""
    parts = [
        *sheet.text,
        *sheet.caption,
        *sheet.markdown,
        *sheet.subheader,
        *sheet.success,
        *sheet.info,
        *sheet.error,
        *sheet.code,
    ]
    return "\n".join(part.value for part in parts)


def saved_marks() -> dict[str, str]:
    """Return the marks in the file."""
    marks: dict[str, str] = json.loads(claims.CLAIM_MARKS_FILE.read_text())
    return marks


def test_sheet_shows_a_claim_beside_the_councils_words(entries: dict[str, results.Entry]) -> None:
    sheet = open_sheet()
    first = entries[min(entries)]
    record = next(record for record in RECORDS if record["item_id"] == first["item"])
    plain = [part.value for part in sheet.text]
    assert plain[0] == first["claim"] and f"“{first['passage']}”" in plain
    assert any(record["minutes_text"] in text for text in plain)
    assert f"{record['item_title']}\nSandwell Cabinet, 22 June 2022" in plain
    assert "Claim 1 of 3" in shown(sheet)
    assert not claims.CLAIM_MARKS_FILE.exists()


def test_text_from_claims_and_minutes_is_never_read_as_formatting(
    entries: dict[str, results.Entry],
) -> None:
    sheet = open_sheet()
    for _ in entries:
        formatted = [*sheet.markdown, *sheet.caption, *sheet.subheader]
        assert not any("](x)" in part.value for part in formatted)
        press(sheet, "Yes")


@pytest.mark.parametrize(
    ("label", "mark"), [("Yes", "yes"), ("No", "no"), ("Not sure", "not sure")]
)
def test_mark_is_saved_at_once_and_the_next_claim_is_shown(
    entries: dict[str, results.Entry], label: str, mark: str
) -> None:
    sheet = press(open_sheet(), label)
    assert saved_marks() == {min(entries): mark}
    assert "Claim 2 of 3" in shown(sheet)


def test_marking_carries_on_another_day_where_it_stopped(
    entries: dict[str, results.Entry],
) -> None:
    press(open_sheet(), "No")
    sheet = open_sheet()
    assert "Claim 2 of 3" in shown(sheet)
    press(press(sheet, "Next"), "Yes")
    sheet = open_sheet()
    assert "Claim 2 of 3" in shown(sheet)
    press(sheet, "Not sure")
    first, second, third = sorted(entries)
    assert saved_marks() == {first: "no", second: "not sure", third: "yes"}


def test_claim_that_was_skipped_comes_back_at_the_end(entries: dict[str, results.Entry]) -> None:
    sheet = press(press(press(open_sheet(), "Next"), "Yes"), "Yes")
    assert "Claim 1 of 3" in shown(sheet)
    assert "All 3 claims are marked" in shown(press(sheet, "Yes"))


def test_mark_can_be_seen_and_changed(entries: dict[str, results.Entry]) -> None:
    sheet = open_sheet()
    assert [button.disabled for button in sheet.button if button.label == "Back"] == [True]
    press(press(sheet, "No"), "Back")
    chosen = [button.label for button in sheet.button if button.proto.type == "primary"]
    assert chosen == ["No"]
    assert "Your mark: No." in shown(sheet)
    press(sheet, "Yes")
    assert saved_marks() == {min(entries): "yes"}


def mark_all(sheet: AppTest) -> AppTest:
    """Mark every claim as right."""
    while any(button.label == "Yes" for button in sheet.button):
        press(sheet, "Yes")
    return sheet


def test_finished_sheet_shows_the_cost_and_the_judge_takes_the_marks_as_they_are(
    entries: dict[str, results.Entry],
) -> None:
    budget.save_spending(0.14, budget.SPENDING_FILE)
    sheet = mark_all(open_sheet())
    text = shown(sheet)
    loaded, records, _ = claims.read_claims()
    most = claims.most_to_judge(judge.MODEL, loaded, loaded, records)
    assert 0.06 < most < 0.10  # three claims, each with a long reply at two cents
    assert "All 3 claims are marked" in text and "python -m scoring judge" in text
    assert rf"costs up to \${most:.2f}. \$0.14 of the \$1.60 limit is spent so far" in text
    judge.check_claims(set(loaded), claims.read_marks())
    assert "Claim 3 of 3" in shown(press(sheet, "Back"))
    assert "Claim 1 of 3" not in shown(open_sheet())  # another day, it still says it is done


def test_marks_cannot_change_once_the_judge_has_started(
    entries: dict[str, results.Entry],
) -> None:
    mark_all(open_sheet())
    results.write_json(claims.judge_file("gpt-6.1-terra"), {"settings": {}, "results": {}})
    sheet = open_sheet()
    assert "The judge has started" in shown(sheet)
    assert len(sheet.button) == 0


def test_time_left_is_shown_after_five_claims(
    entries: dict[str, results.Entry], monkeypatch: pytest.MonkeyPatch
) -> None:
    named = {claims.claim_name(entry): entry for entry in (claim(f"Claim {n}.") for n in range(8))}
    results.write_json(claims.CLAIMS_FILE, named)
    clock = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    sheet = open_sheet()
    for seconds in (120, 100, 9000, 120, 130):
        assert "at your pace" not in shown(sheet)
        clock[0] += seconds
        press(sheet, "Yes")
        if seconds == 9000:  # changing a mark is not counted as marking another claim
            press(press(sheet, "Back"), "No")
    # The middle time is two minutes, and three claims are left. The long break is ignored.
    assert "Time left at your pace so far: about 6 min." in shown(sheet)


@pytest.mark.parametrize(
    ("entry", "name", "message"),
    [
        ({**CLAIMS[0], "changed": True}, None, "should have these parts only"),
        ({"claim": "A.", "item": 11}, None, "should have these parts only"),
        (CLAIMS[0], "changed 1", "claim changed 1 should be named"),
        (claim("A.", passage="The library will shut."), None, "the passage is not in item 11"),
        (claim("A.", item=99), None, "item 99 is not saved here"),
    ],
)
def test_file_that_could_give_away_a_changed_claim_or_is_wrong_is_refused(
    entries: dict[str, results.Entry], entry: dict[str, Any], name: str | None, message: str
) -> None:
    results.write_json(claims.CLAIMS_FILE, {name or claims.claim_name(entry): entry})
    sheet = open_sheet()
    assert message in shown(sheet)
    assert len(sheet.button) == 0


@pytest.mark.parametrize(
    ("marks", "message"),
    [({"other": "yes"}, "claims that are not here"), ({"a": "fine"}, "mark for claim a")],
)
def test_marks_that_do_not_fit_the_claims_are_refused(
    entries: dict[str, results.Entry], marks: dict[str, str], message: str
) -> None:
    results.write_json(claims.CLAIM_MARKS_FILE, marks)
    assert message in shown(open_sheet())


def test_file_with_no_claims_is_refused(entries: dict[str, results.Entry]) -> None:
    results.write_json(claims.CLAIMS_FILE, {})
    assert "holds no claims" in shown(open_sheet())


def test_missing_claims_file_gives_a_message(entries: dict[str, results.Entry]) -> None:
    claims.CLAIMS_FILE.unlink()
    assert "claims.json" in shown(open_sheet())


def test_page_says_that_some_claims_are_changed_but_not_how_many(
    entries: dict[str, results.Entry],
) -> None:
    text = shown(open_sheet())
    assert "Some have been changed on purpose" in text
    named = json.loads(claims.CLAIMS_FILE.read_text())
    assert all(set(entry) == set(claims.PARTS) for entry in named.values())


def test_file_is_left_whole_if_saving_stops_half_way(
    entries: dict[str, results.Entry], monkeypatch: pytest.MonkeyPatch
) -> None:
    press(open_sheet(), "Yes")
    before = saved_marks()
    assert not list(results.SCORING_DIR.glob("*.new"))

    def stop(path: Path, text: str, encoding: str) -> None:
        path.write_bytes(b"{")
        raise OSError("The disk is full")

    monkeypatch.setattr(Path, "write_text", stop)
    with pytest.raises(OSError, match="full"):
        results.write_json(claims.CLAIM_MARKS_FILE, {})
    assert saved_marks() == before
