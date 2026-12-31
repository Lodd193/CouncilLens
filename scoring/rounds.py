"""Hold the paid scoring to one round.

The project owner agreed to one round, up to the limit in budget.py. A round is one set of
answers and one judge, each with settings that never change. Before the first request is sent,
the settings are written beside the total in spending.json, and then the number of results as
they arrive. The same settings can carry on or try again after a lost connection. If the first
request is refused at no cost, as with a wrong key, the round has not started and its record is
removed. A run that would start again with others is refused, even if the results have been
moved or deleted.

This stops mistakes. It can't stop someone who deletes both the results and spending.json, or
who uses a second copy of the project. README.md says so.
"""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from scoring.budget import (
    SPENDING_FILE,
    RefusedError,
    StopScoringError,
    read_spending,
    save_spending,
)
from scoring.results import ASK_FIRST, Entry, SavedResults, read_json, write_json

# The files that hold paid results. Any of them shows that money has been spent.
PAID_FILES = ("answers.json", "judge_*.json")


class RoundResults(SavedResults):
    """Saved results for one part of the round, "answers" or "judge"."""

    def __init__(self, part: str, path: Path, settings: dict[str, str]) -> None:
        super().__init__(path, settings)
        self.part = part
        self.already_started = False
        if not SPENDING_FILE.exists():
            if any(any(SPENDING_FILE.parent.glob(name)) for name in PAID_FILES):
                raise ValueError(
                    f"{SPENDING_FILE} is missing, but there are paid results beside it, so the "
                    f"total spent is not known. Put the file back. {ASK_FIRST}"
                )
            return
        started = read_json(SPENDING_FILE).get(part)
        if started is None:
            return
        self.already_started = True
        changed = [name for name in settings if started["settings"].get(name) != settings[name]]
        if changed:
            raise ValueError(
                f"The {part} part of the round was started with different "
                f"{' and '.join(changed)}. {self.held_to(started['settings'])} {ASK_FIRST}"
            )
        if len(self.entries) < started["results"]:
            raise ValueError(
                f"{started['results']} results were paid for, but {path} holds "
                f"{len(self.entries)}. Put the file back. {ASK_FIRST}"
            )

    def add(self, name: str, entry: Entry) -> None:
        """Keep one result, and write down how many there are."""
        super().add(name, entry)
        self.write_down()

    def held_to(self, settings: Mapping[str, str]) -> str:
        """Say in plain words which model this part of the round has to use."""
        return f"This round can only use {settings['model']} for the {self.part}."

    @contextmanager
    def started(self) -> Iterator[None]:
        """Record this part of the round before any request is sent.

        If this run began the round and was refused at no cost before it saved a result, the
        record is removed. An earlier run may have been charged, so its record is always kept.
        """
        self.write_down()
        try:
            yield
        except RefusedError:
            if not self.already_started and not self.entries:
                self.remove_record()
            raise
        except StopScoringError as error:
            raise StopScoringError(f"{error} {self.held_to(self.settings)}") from error

    def remove_record(self) -> None:
        """Take this part of the round out of the file, and keep the total."""
        saved = read_json(SPENDING_FILE)
        del saved[self.part]
        write_json(SPENDING_FILE, saved)

    def write_down(self) -> None:
        """Write down the settings and the number of results."""
        started = {"settings": self.settings, "results": len(self.entries)}
        save_spending(read_spending(), SPENDING_FILE, {self.part: started})
