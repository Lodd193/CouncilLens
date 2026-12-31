"""Search the saved council minutes by word and by meaning.

The search index holds the same agenda items in two forms:

- a SQLite database, for word search
- a ChromaDB collection, for meaning search

ChromaDB's built-in model runs on this computer, so no minutes or questions are sent
anywhere. It only reads short pieces of text, so longer items are split up for the
search. Results are always whole agenda items.
"""

import json
import re
import shutil
import sqlite3
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any, TypedDict, cast

import chromadb
from chromadb.api.client import Client
from chromadb.api.collection_configuration import CreateHNSWConfiguration
from chromadb.config import Settings
from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2

from modules.records import RECORD_FIELDS, Record

DATA_DIR = Path("data")
# A folder in data/ for scoring. It holds no minutes, so it is never read as a council's.
SCORING_FOLDER = "scoring"
INDEX_DIR = Path("search_index")
WORDS_FILE = "words.sqlite"
COLLECTION_NAME = "agenda_items"

# The model reads about 180 words at a time. The rest of the space is for the title.
PIECE_WORDS = 140
PIECE_OVERLAP = 30

# How many results each search passes on, and how quickly lower places lose value when
# the two lists are combined. 60 is the usual starting value for this method, which is
# called reciprocal rank fusion.
CANDIDATES = 50
PIECES_TO_FETCH = 200
RANK_CONSTANT = 60

# ChromaDB takes shortcuts to save time. With only a few thousand pieces there is no need,
# so these settings make it look thoroughly and give the same results after every rebuild.
THOROUGHNESS: CreateHNSWConfiguration = {
    "space": "cosine",
    "ef_construction": 400,
    "ef_search": 2000,
    "max_neighbors": 32,
}

BATCH_SIZE = 200

# Words that say nothing about the subject of a question.
COMMON_WORDS = frozenset(
    [
        "a",
        "about",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "in",
        "is",
        "it",
        "its",
        "me",
        "of",
        "on",
        "or",
        "say",
        "tell",
        "that",
        "the",
        "their",
        "there",
        "these",
        "they",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
    ]
)

# Turns texts into lists of numbers that capture their meaning.
Embedder = Callable[[list[str]], Any]


class Meeting(TypedDict):
    """One meeting in the index, and how many of its agenda items have text."""

    council: str
    committee: str
    meeting_id: int
    meeting_date: str
    items: int


class IndexTotals(TypedDict):
    """How much a new index holds."""

    items: int
    pieces: int


# Building the index


def load_records(data_dir: Path = DATA_DIR) -> list[Record]:
    """Return every saved agenda item that has some text to search."""
    records = []
    for path in sorted(Path(data_dir).glob("*/*/*.json")):
        if path.parent.parent.name == SCORING_FOLDER:
            continue
        for record in json.loads(path.read_text(encoding="utf-8")):
            if record["minutes_text"] or record["decision_text"]:
                records.append(record)
    return records


def format_date(iso_date: str) -> str:
    """Turn 2022-06-22 into 22 June 2022."""
    day = date.fromisoformat(iso_date)
    return f"{day.day} {day:%B %Y}"


def describe_meeting(record: Record | Meeting) -> str:
    """Name the council, committee and date, which are shown with every result."""
    return f"{record['council']} {record['committee']}, {format_date(record['meeting_date'])}"


def item_text(record: Record) -> str:
    """Return the minutes, adding the decision if the minutes do not already include it."""
    minutes, decision = record["minutes_text"], record["decision_text"]
    if decision and decision not in minutes:
        return f"{minutes}\n{decision}".strip()
    return minutes


def split_into_pieces(
    text: str, size: int = PIECE_WORDS, overlap: int = PIECE_OVERLAP
) -> list[str]:
    """Split text into pieces of a set number of words, each repeating the end of the last."""
    words = text.split()
    pieces = []
    for start in range(0, len(words), size - overlap):
        pieces.append(" ".join(words[start : start + size]))
        if start + size >= len(words):
            break
    return pieces


def make_embedder() -> Embedder:
    """Return a function that turns texts into lists of numbers that capture meaning.

    The first use downloads the model (about 80 MB) to ~/.cache/chroma.
    """
    return ONNXMiniLM_L6_V2()


def date_number(iso_date: str) -> int:
    """Turn 2022-06-22 into 20220622, because ChromaDB can only compare numbers."""
    return int(iso_date.replace("-", ""))


def open_chroma(index_dir: Path) -> Client:
    """Open the meaning index, with ChromaDB's usage statistics turned off."""
    settings = Settings(anonymized_telemetry=False)
    client = chromadb.PersistentClient(path=str(Path(index_dir).resolve()), settings=settings)
    # ChromaDB says it returns a general type here, which leaves out the close method.
    return cast(Client, client)


def build_word_index(records: list[Record], index_dir: Path) -> None:
    """Save the records in SQLite, with a word index over the title and text."""
    connection = sqlite3.connect(index_dir / WORDS_FILE)
    with connection:
        connection.execute(f"CREATE TABLE items ({', '.join(RECORD_FIELDS)})")
        connection.execute(
            "CREATE VIRTUAL TABLE words USING fts5"
            "(title, body, tokenize = 'porter unicode61 remove_diacritics 2')"
        )
        for number, record in enumerate(records, start=1):
            connection.execute(
                f"INSERT INTO items (rowid, {', '.join(RECORD_FIELDS)}) "
                f"VALUES (:number, :{', :'.join(RECORD_FIELDS)})",
                {"number": number, **record},
            )
            connection.execute(
                "INSERT INTO words (rowid, title, body) VALUES (?, ?, ?)",
                [number, record["item_title"], item_text(record)],
            )
    connection.close()


def build_meaning_index(records: list[Record], index_dir: Path, embed: Embedder) -> int:
    """Save a ChromaDB entry for each piece of each record. Return how many were saved."""
    entries: list[tuple[str, str, dict[str, str | int]]] = []
    for number, record in enumerate(records, start=1):
        details: dict[str, str | int] = {
            "item": number,
            "council": record["council"],
            "committee": record["committee"],
            "date": date_number(record["meeting_date"]),
        }
        for part, piece in enumerate(split_into_pieces(item_text(record))):
            entries.append((f"{number}-{part}", f"{record['item_title']}\n{piece}", details))

    with open_chroma(index_dir) as client:
        collection = client.create_collection(
            COLLECTION_NAME,
            embedding_function=None,
            configuration={"hnsw": THOROUGHNESS},
        )
        for start in range(0, len(entries), BATCH_SIZE):
            batch = entries[start : start + BATCH_SIZE]
            collection.add(
                ids=[name for name, _, _ in batch],
                embeddings=embed([text for _, text, _ in batch]),
                metadatas=[details for _, _, details in batch],
            )
            print(f"  {min(start + BATCH_SIZE, len(entries))} of {len(entries)} pieces done")
    return len(entries)


def build_index(
    data_dir: Path = DATA_DIR, index_dir: Path = INDEX_DIR, embed: Embedder | None = None
) -> IndexTotals:
    """Build a fresh index and swap it in once it is complete."""
    records = load_records(data_dir)
    if not records:
        raise ValueError(f"there are no saved minutes in {data_dir}")

    index_dir = Path(index_dir)
    new_dir = index_dir.with_name(index_dir.name + "_new")
    shutil.rmtree(new_dir, ignore_errors=True)
    new_dir.mkdir(parents=True)

    build_word_index(records, new_dir)
    pieces = build_meaning_index(records, new_dir, embed or make_embedder())

    shutil.rmtree(index_dir, ignore_errors=True)
    new_dir.rename(index_dir)
    return {"items": len(records), "pieces": pieces}


# Searching


def quoted_phrases(question: str) -> str:
    """Return a SQLite search for the phrases in quotation marks, or an empty string."""
    phrases = re.findall(r'["“”]([^"“”]+)["“”]', question)
    cleaned = [" ".join(re.findall(r"\w+", phrase)) for phrase in phrases]
    return " AND ".join(f'"{phrase}"' for phrase in cleaned if phrase)


def combine_rankings(rankings: Sequence[Sequence[int]]) -> list[int]:
    """Combine ranked lists into one. Items near the top of either list do well."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for place, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0) + 1 / (RANK_CONSTANT + place)
    # The item number settles ties, so the order is always the same.
    return sorted(scores, key=lambda item: (-scores[item], item))


class SearchIndex:
    """Answers searches from an index made by build_index."""

    def __init__(self, index_dir: Path = INDEX_DIR, embed: Embedder | None = None) -> None:
        words_file = Path(index_dir) / WORDS_FILE
        if not words_file.exists():
            raise FileNotFoundError("the search index has not been built")
        self.connection = sqlite3.connect(words_file, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.client = open_chroma(index_dir)
        self.collection = self.client.get_collection(COLLECTION_NAME, embedding_function=None)
        self.embed = embed or make_embedder()

    def close(self) -> None:
        """Close both halves of the index, so that its files can be replaced."""
        self.connection.close()
        self.client.close()

    def committees(self) -> list[tuple[str, str]]:
        """Return each (council, committee) pair in the index."""
        rows = self.connection.execute(
            "SELECT DISTINCT council, committee FROM items ORDER BY council, committee"
        )
        return [(row["council"], row["committee"]) for row in rows]

    def meetings(self, council: str | None = None, committee: str | None = None) -> list[Meeting]:
        """Return the meetings in the index, newest first."""
        rows = self.connection.execute(
            "SELECT council, committee, meeting_id, meeting_date, count(*) AS items FROM items "
            "WHERE (?1 IS NULL OR council = ?1) AND (?2 IS NULL OR committee = ?2) "
            "GROUP BY council, committee, meeting_id "
            "ORDER BY meeting_date DESC, council, committee, meeting_id",
            [council, committee],
        )
        return [cast(Meeting, dict(row)) for row in rows]

    def meeting_items(self, council: str, committee: str, meeting_id: int) -> list[Record]:
        """Return every agenda item of one meeting that has text, in the council's order."""
        rows = self.connection.execute(
            "SELECT * FROM items WHERE council = ? AND committee = ? AND meeting_id = ? "
            "ORDER BY rowid",
            [council, committee, meeting_id],
        )
        return [cast(Record, dict(row)) for row in rows]

    def date_range(self) -> tuple[str, str]:
        """Return the earliest and latest meeting dates in the index."""
        earliest, latest = self.connection.execute(
            "SELECT min(meeting_date), max(meeting_date) FROM items"
        ).fetchone()
        return earliest, latest

    def search_words(self, question: str, filters: dict[str, str]) -> list[int]:
        """Return item numbers that share words with the question, best first.

        If the question has a phrase in quotation marks, only items with that phrase count.
        """
        match = quoted_phrases(question)
        if not match:
            words = [w for w in re.findall(r"\w+", question.lower()) if w not in COMMON_WORDS]
            match = " OR ".join(f'"{word}"' for word in words)
        if not match:
            return []
        conditions = {
            "council": "council = ?",
            "committee": "committee = ?",
            "date_from": "meeting_date >= ?",
            "date_to": "meeting_date <= ?",
        }
        where = "".join(f" AND {conditions[name]}" for name in filters)
        rows = self.connection.execute(
            "SELECT items.rowid AS item FROM words JOIN items ON items.rowid = words.rowid "
            f"WHERE words MATCH ?{where} ORDER BY bm25(words), items.rowid LIMIT ?",
            [match, *filters.values(), CANDIDATES],
        )
        return [row["item"] for row in rows]

    def search_meaning(self, question: str, filters: dict[str, str]) -> list[int]:
        """Return item numbers with a similar meaning to the question, best first."""
        conditions: dict[str, Callable[[str], dict[str, Any]]] = {
            "council": lambda value: {"council": value},
            "committee": lambda value: {"committee": value},
            "date_from": lambda value: {"date": {"$gte": date_number(value)}},
            "date_to": lambda value: {"date": {"$lte": date_number(value)}},
        }
        where = [conditions[name](value) for name, value in filters.items()]
        found = self.collection.query(
            query_embeddings=self.embed([question]),
            n_results=PIECES_TO_FETCH,
            where={"$and": where} if len(where) > 1 else (where[0] if where else None),
            include=["metadatas"],
        )
        # Several pieces can come from one item. Keep the item's best place.
        [pieces] = found["metadatas"] or [[]]
        items = dict.fromkeys(cast(int, details["item"]) for details in pieces)
        return list(items)[:CANDIDATES]

    def search(
        self,
        question: str,
        council: str | None = None,
        committee: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 10,
    ) -> list[Record]:
        """Return the agenda items that best match a question, as records.

        Dates are written as 2022-06-22, and both ends are included.
        """
        if not question.strip():
            return []
        choices = {
            "council": council,
            "committee": committee,
            "date_from": date_from,
            "date_to": date_to,
        }
        filters = {name: value for name, value in choices.items() if value}
        by_word = self.search_words(question, filters)
        by_meaning = self.search_meaning(question, filters)
        if quoted_phrases(question):
            by_meaning = [item for item in by_meaning if item in by_word]
        ranking = combine_rankings([by_word, by_meaning])
        return [self.get_item(item) for item in ranking[:limit]]

    def get_item(self, number: int) -> Record:
        """Return the record with this number in the index."""
        row = self.connection.execute("SELECT * FROM items WHERE rowid = ?", [number]).fetchone()
        return cast(Record, dict(row))
