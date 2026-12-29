"""Tests for the search, the rebuild command and the app.

They use invented minutes and a simple stand-in for the model, so they need no internet.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Never
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from modules import collector, rebuild, search
from modules.records import Record
from tests.helpers import make_record

# The stand-in treats words in the same group as having the same meaning.
MEANINGS = [
    {"homelessness", "sleeping", "rough"},
    {"library", "books", "reading"},
    {"roads", "potholes", "highway"},
]


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Stand in for the model: count the words of each group in each text."""
    vectors = []
    for text in texts:
        words = set(text.lower().replace("?", "").split())
        vectors.append([float(len(words & group)) for group in MEANINGS] + [0.1])
    return vectors


LONG_TEXT = "Members spoke at length. " * 200 + "The clock tower will be repaired."

SANDWELL = [
    make_record(1, "Homelessness Strategy", "Approval was sought for the homelessness strategy."),
    make_record(2, "Example Library", "The library will open on Saturdays.", day="2023-03-01"),
    make_record(3, "Private Contract", ""),
    make_record(4, "Long Item", LONG_TEXT, day="2023-03-01"),
]
WOLVERHAMPTON = [
    make_record(
        1,
        "Example Library Repairs",
        "The library roof will be repaired.",
        council="Wolverhampton",
        day="2024-01-10",
        decision="That £5,000 be spent.",
    ),
]


def save(data_dir: Path, council: str, records: list[Record]) -> None:
    """Save records where the collector would put them."""
    path = data_dir / council / "cabinet" / "1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records), encoding="utf-8")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a temporary project folder with saved minutes and the stand-in model."""
    save(tmp_path / "data", "sandwell", SANDWELL)
    save(tmp_path / "data", "wolverhampton", WOLVERHAMPTON)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(search, "make_embedder", lambda: fake_embed)
    return tmp_path


@pytest.fixture
def index(project: Path) -> Iterator[search.SearchIndex]:
    """Build and open an index of the invented minutes."""
    search.build_index()
    index = search.SearchIndex()
    yield index
    index.close()


def search_once(question: str) -> list[Record]:
    """Open the index, search it and close it, so that it can be rebuilt afterwards."""
    index = search.SearchIndex()
    results = index.search(question)
    index.close()
    return results


def titles(results: list[Record]) -> list[str]:
    """Return the titles of some results, in order."""
    return [record["item_title"] for record in results]


# Splitting and combining


def test_pieces_overlap_and_cover_every_word() -> None:
    words = [str(number) for number in range(10)]
    pieces = search.split_into_pieces(" ".join(words), size=4, overlap=1)
    assert pieces == ["0 1 2 3", "3 4 5 6", "6 7 8 9"]


def test_short_and_empty_text() -> None:
    assert search.split_into_pieces("a b c") == ["a b c"]
    assert search.split_into_pieces("") == []


def test_items_in_both_rankings_come_first() -> None:
    assert search.combine_rankings([[1, 2, 3], [2, 4]]) == [2, 1, 4, 3]


# Searching


def test_word_search_finds_an_exact_term(index: search.SearchIndex) -> None:
    # The stand-in model does not know this word, so only word search can find it.
    assert titles(index.search("saturdays"))[0] == "Example Library"


def test_meaning_search_finds_related_words(index: search.SearchIndex) -> None:
    question = "people sleeping rough"
    assert index.search_words(question, {}) == []
    assert titles(index.search(question))[0] == "Homelessness Strategy"


def test_quoted_phrase_only_finds_items_with_that_phrase(index: search.SearchIndex) -> None:
    assert titles(index.search('"clock tower"')) == ["Long Item"]
    assert titles(index.search("“library will open”")) == ["Example Library"]
    assert index.search('"tower clock"') == []


def test_result_is_the_whole_item_and_appears_once(index: search.SearchIndex) -> None:
    results = [r for r in index.search("members spoke") if r["item_title"] == "Long Item"]
    assert results == [SANDWELL[3]]


def test_decision_can_be_searched(index: search.SearchIndex) -> None:
    assert titles(index.search('"5,000"')) == ["Example Library Repairs"]


def test_item_with_a_decision_but_no_minutes_can_be_searched(project: Path) -> None:
    only = make_record(5, "Bridge", "", decision="That the bridge be painted.")
    save(project / "data", "sandwell", [*SANDWELL, only])
    search.build_index()
    assert titles(search_once('"bridge be painted"')) == ["Bridge"]


def test_chromadb_does_not_send_usage_statistics(index: search.SearchIndex) -> None:
    assert index.client.get_settings().anonymized_telemetry is False


def test_items_without_text_are_left_out(index: search.SearchIndex) -> None:
    assert "Private Contract" not in titles(index.search("private contract"))


@pytest.mark.parametrize("question", ["", "   ", "???", '"', '""', "what is the", "roof* OR (NEAR"])
def test_awkward_questions_do_not_fail(index: search.SearchIndex, question: str) -> None:
    index.search(question)


# Filters


def test_council_filter(index: search.SearchIndex) -> None:
    results = index.search("library", council="Wolverhampton")
    assert titles(results) == ["Example Library Repairs"]


@pytest.mark.parametrize("method", ["search_words", "search_meaning"])
def test_date_filter_includes_both_ends(index: search.SearchIndex, method: str) -> None:
    filters = {"date_from": "2023-03-01", "date_to": "2023-03-01"}
    results = [index.get_item(item) for item in getattr(index, method)("library", filters)]
    assert {record["meeting_date"] for record in results} == {"2023-03-01"}
    assert "Example Library" in titles(results)


def test_all_filters_together(index: search.SearchIndex) -> None:
    results = index.search(
        "library",
        council="Sandwell",
        committee="Cabinet",
        date_from="2022-01-01",
        date_to="2022-12-31",
    )
    assert {(r["council"], r["meeting_date"]) for r in results} == {("Sandwell", "2022-06-22")}


# Rebuilding


def test_rebuilding_gives_the_same_results(project: Path) -> None:
    search.build_index()
    before = search_once("library repairs")
    search.build_index()
    assert search_once("library repairs") == before


def test_withdrawn_minutes_leave_the_index(project: Path) -> None:
    search.build_index()
    assert "Example Library Repairs" in titles(search_once("library"))
    (project / "data" / "wolverhampton" / "cabinet" / "1.json").unlink()
    search.build_index()
    assert "Example Library Repairs" not in titles(search_once("library"))


def test_failed_build_keeps_the_old_index(project: Path) -> None:
    search.build_index()

    def broken_embed(texts: list[str]) -> Never:
        raise RuntimeError("model failed")

    with pytest.raises(RuntimeError):
        search.build_index(embed=broken_embed)
    assert titles(search_once("clock tower"))[0] == "Long Item"


def test_rebuild_command_collects_then_builds(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    collect = Mock(return_value=0)
    monkeypatch.setattr(collector, "main", collect)
    assert rebuild.main([]) == 0
    collect.assert_called_once_with()
    assert Path("search_index/words.sqlite").exists()


def test_rebuild_command_can_use_saved_minutes(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(collector, "main", lambda: pytest.fail("should not collect"))
    assert rebuild.main(["--saved"]) == 0


def test_rebuild_command_reports_a_failed_collection(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(collector, "main", lambda: 1)
    assert rebuild.main([]) == 1
    assert Path("search_index/words.sqlite").exists()


def test_rebuild_command_without_minutes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert rebuild.main(["--saved"]) == 1
    assert "no saved minutes" in capsys.readouterr().out


def test_rebuild_command_explains_a_problem_with_the_files(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(search, "build_index", Mock(side_effect=PermissionError("in use")))
    assert rebuild.main(["--saved"]) == 1
    assert "Could not build the index: in use" in capsys.readouterr().out


# The app


def test_app_explains_a_missing_index(app: AppTest) -> None:
    app.run()
    assert not app.exception
    assert "python -m modules.rebuild" in app.warning[0].value


def test_app_shows_the_right_council_and_date(app: AppTest) -> None:
    search.build_index()
    app.run()
    app.text_input[0].set_value('"library roof"').run()
    assert not app.exception
    assert app.text[0].value == "Example Library Repairs"
    assert "Wolverhampton Cabinet, 10 January 2024" in [caption.value for caption in app.caption]


def test_app_filters_by_council(app: AppTest) -> None:
    search.build_index()
    app.run()
    app.text_input[0].set_value("library")
    app.selectbox[0].set_value("Wolverhampton").run()
    assert not app.exception
    shown = [caption.value for caption in app.caption if "Cabinet" in caption.value]
    assert shown == ["Wolverhampton Cabinet, 10 January 2024"]
