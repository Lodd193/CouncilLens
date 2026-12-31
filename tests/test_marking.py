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


WAIT = {"seconds": 0.0}


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let the tests move the clock on, so that each press looks as slow as a person's."""
    real = time.monotonic
    WAIT["seconds"] = 0.0
    monkeypatch.setattr(time, "monotonic", lambda: real() + WAIT["seconds"])


def open_sheet() -> AppTest:
    """Open the marking sheet as if for the first time that day."""
    return AppTest.from_file(SHEET, default_timeout=30).run()


def press(sheet: AppTest, label: str, after: float = 10) -> AppTest:
    """Press the button with this label, after this many seconds."""
    WAIT["seconds"] += after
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


def test_page_left_open_cannot_change_a_mark_after_the_judge_has_started(
    entries: dict[str, results.Entry],
) -> None:
    mark_all(open_sheet())
    before = saved_marks()
    for start in ("a verdict", "a request that may be charged"):
        sheet = press(open_sheet(), "Back")
        if start == "a verdict":
            results.write_json(claims.judge_file(judge.MODEL), {})
        else:
            budget.save_spending(0.1, budget.SPENDING_FILE, {"judge": {}})
        press(sheet, "No")
        assert saved_marks() == before
        assert "The judge has started" in shown(sheet)
        claims.judge_file(judge.MODEL).unlink(missing_ok=True)


def test_answers_that_were_paid_for_do_not_close_the_sheet(
    entries: dict[str, results.Entry],
) -> None:
    budget.save_spending(0.1, budget.SPENDING_FILE, {"answers": {}})
    assert "Claim 1 of 3" in shown(open_sheet())


def test_double_click_marks_one_claim_only(entries: dict[str, results.Entry]) -> None:
    sheet = press(open_sheet(), "Yes")
    press(sheet, "Yes", after=0.3)
    assert saved_marks() == {min(entries): "yes"}
    assert "Claim 2 of 3" in shown(sheet)
    assert "too quick" in sheet.toast[0].value
    press(sheet, "Yes", after=1)
    assert len(saved_marks()) == 2


def test_buttons_and_closest_words_come_after_the_whole_item(
    entries: dict[str, results.Entry],
) -> None:
    sheet = open_sheet()
    first = entries[min(entries)]
    record = next(record for record in RECORDS if record["item_id"] == first["item"])
    order = [
        str(getattr(part, "label" if part.type == "button" else "value", "")) for part in sheet.main
    ]
    places = [
        next(place for place, text in enumerate(order) if words in text)
        for words in (first["claim"], record["minutes_text"], f"“{first['passage']}”")
    ]
    assert places == sorted(places)
    # The claim is repeated beside the buttons, because the page stays there after a mark.
    assert places[-1] < order.index(first["claim"], places[-1]) < order.index("Yes")


def test_sheet_refuses_more_claims_than_the_judge_will_take(
    entries: dict[str, results.Entry],
) -> None:
    for count, message in ((30, "Claim 1 of 30"), (31, "31 claims, but this round may judge 30")):
        made = [claim(f"Claim {number}.") for number in range(count)]
        results.write_json(claims.CLAIMS_FILE, {claims.claim_name(entry): entry for entry in made})
        assert message in shown(open_sheet())


def test_same_wording_about_two_items_makes_two_names() -> None:
    names = {claims.claim_name(claim("A.", item)) for item in (11, 12)}
    assert len(names | {claims.claim_name(claim("A.", passage="The library"))}) == 3


def test_time_left_is_shown_after_five_claims(entries: dict[str, results.Entry]) -> None:
    named = {claims.claim_name(entry): entry for entry in (claim(f"Claim {n}.") for n in range(8))}
    results.write_json(claims.CLAIMS_FILE, named)
    sheet = open_sheet()
    for seconds in (120, 100, 9000, 120, 130):
        assert "at your pace" not in shown(sheet)
        press(sheet, "Yes", after=seconds)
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
        (claim(" "), None, "has no words for its claim"),
        (claim("A.", passage=""), None, "has no words for its passage"),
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
    text = shown(open_sheet())
    assert "There is no claims file yet. It should be saved as data/scoring/claims.json." in text
    assert "Errno" not in text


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
