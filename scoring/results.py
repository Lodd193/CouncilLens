"""Save paid results as they arrive, so that a run can stop and carry on later."""

import json
from pathlib import Path
from typing import Any, cast

from modules.search import DATA_DIR

# Everything here can contain council text, so it stays in data/, which is not uploaded.
SCORING_DIR = DATA_DIR / "scoring"

Entry = dict[str, Any]


def read_json(path: Path) -> dict[str, Any]:
    """Return what a JSON file holds. Every file used in scoring holds names and values."""
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def write_json(path: Path, value: object) -> None:
    """Save a value as JSON, making its folder if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


class SavedResults:
    """Results by name, with the settings that produced them.

    The settings include fingerprints of the questions, the minutes and the instructions to
    the model. Results made with different settings can't be mixed, because the scores would
    mean nothing.
    """

    def __init__(self, path: Path, settings: dict[str, str]) -> None:
        self.path, self.settings = path, settings
        self.entries: dict[str, Entry] = {}
        if path.exists():
            saved = read_json(path)
            changed = [name for name in settings if saved["settings"].get(name) != settings[name]]
            if changed:
                raise ValueError(
                    f"{path} was made with different {' and '.join(changed)}. "
                    "Move it somewhere else before starting again."
                )
            self.entries = saved["results"]

    def add(self, name: str, entry: Entry) -> None:
        """Keep one result, and save them all at once."""
        self.entries[name] = entry
        write_json(self.path, {"settings": self.settings, "results": self.entries})
