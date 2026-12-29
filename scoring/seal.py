"""Seal the record of changed claims, so that it can't be altered after the marking.

The record says which claims were changed. Before the marking starts, only its fingerprint is
published. After the marking, the record is published too, and anyone can check that the two
match. A long random code in the record stops the contents being guessed from the fingerprint.
"""

import secrets
from pathlib import Path

from scoring.questions import fingerprint
from scoring.results import read_json, write_json

CODE = "random_code"


def seal(path: Path, project: Path) -> str:
    """Add a random code to the record if it has none, and return the fingerprint."""
    if path.resolve().is_relative_to(project.resolve()):
        raise ValueError("keep the record outside the project folder until the marking is done")
    record = read_json(path, "changed")
    if CODE not in record:
        record[CODE] = secrets.token_hex(32)
        write_json(path, record)
    return fingerprint(record)


def open_record(path: Path, published: str) -> set[str]:
    """Return the names of the changed claims, if the record matches its fingerprint."""
    record = read_json(path, "changed")
    if fingerprint(record) != published:
        raise ValueError("the record does not match the fingerprint that was published")
    return set(record["changed"])
