"""Save paid results as they arrive, so that a run can stop and carry on later."""

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, cast

from modules.search import DATA_DIR, SCORING_FOLDER

# Everything here can contain council text, so it stays in data/, which is not uploaded.
SCORING_DIR = DATA_DIR / SCORING_FOLDER

Entry = dict[str, Any]

ASK_FIRST = "A second round of scoring needs the project owner's yes first."


def require_parts(value: object, parts: Iterable[str], place: str) -> dict[str, Any]:
    """Return the value if it is a set of names and values that has all of these parts."""
    if not isinstance(value, dict):
        # The fault is in what a file holds, not in the code, so TypeError would mislead.
        raise ValueError(f"{place} should hold names and values")  # noqa: TRY004
    missing = [part for part in parts if part not in value]
    if missing:
        raise ValueError(f"{place} has no {' or '.join(missing)}")
    return cast(dict[str, Any], value)


def read_json(path: Path, *parts: str) -> dict[str, Any]:
    """Return what a JSON file holds, or say which of the parts it needs are missing."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{path} is damaged and can't be read: {error}") from error
    return require_parts(value, parts, str(path))


def write_json(path: Path, value: object) -> None:
    """Save a value as JSON, making its folder if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # The old file stays whole until the new one is ready, in case the computer stops half way.
    temporary = path.with_name(f"{path.name}.new")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_results(path: Path, settings: Mapping[str, str]) -> dict[str, Entry]:
    """Return saved results, but only if they were made with these settings."""
    saved = read_json(path, "settings", "results")
    changed = [name for name in settings if saved["settings"].get(name) != settings[name]]
    if changed:
        raise ValueError(
            f"{path} was made with different {' and '.join(changed)}. "
            f"If that was a mistake, change it back. Leave the file where it is. {ASK_FIRST}"
        )
    return cast(dict[str, Entry], saved["results"])


class SavedResults:
    """Results by name, with the settings that produced them.

    The settings include fingerprints of the questions, the minutes and the instructions to
    the model. Results made with different settings can't be mixed, because the scores would
    mean nothing.
    """

    def __init__(self, path: Path, settings: dict[str, str]) -> None:
        self.path, self.settings = path, settings
        self.entries = read_results(path, settings) if path.exists() else {}

    def add(self, name: str, entry: Entry) -> None:
        """Keep one result, and save them all at once."""
        self.entries[name] = entry
        write_json(self.path, {"settings": self.settings, "results": self.entries})
